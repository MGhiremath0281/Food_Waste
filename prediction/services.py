from datetime import timedelta
from decimal import Decimal

from django.db.models import Avg
from django.utils import timezone

from .ml.predictor import InsufficientData, make_prediction
from .models import ConsumptionRecord, Prediction


def sync_consumption(log):
    """Mirror a WasteLog into ConsumptionRecord (training data) and fill in prediction actuals."""
    ConsumptionRecord.objects.update_or_create(
        provider=log.provider, food_item=log.food_item, date=log.date, meal_type=log.meal_type,
        defaults=dict(
            headcount=log.headcount, is_holiday=log.is_holiday, is_exam=log.is_exam,
            is_event=log.is_event, prepared_qty=log.prepared_qty, consumed_qty=log.consumed_qty,
            is_synthetic=log.is_synthetic,
        ),
    )
    Prediction.objects.filter(
        provider=log.provider, food_item=log.food_item, target_date=log.date, meal_type=log.meal_type
    ).update(actual_qty=log.consumed_qty)


def unsync_consumption(provider, food_item_id, date, meal_type):
    ConsumptionRecord.objects.filter(
        provider=provider, food_item_id=food_item_id, date=date, meal_type=meal_type
    ).delete()
    Prediction.objects.filter(
        provider=provider, food_item_id=food_item_id, target_date=date, meal_type=meal_type
    ).update(actual_qty=None)


def typical_headcount(provider, food_item, meal_type, target_date):
    """Average headcount of the last 4 same-weekday records, else of the last 7 records."""
    base = ConsumptionRecord.objects.filter(
        provider=provider, food_item=food_item, meal_type=meal_type, date__lt=target_date
    )
    same_dow = [r for r in base.order_by("-date").values("date", "headcount")[:60]
                if r["date"].weekday() == target_date.weekday()][:4]
    if same_dow:
        return round(sum(r["headcount"] for r in same_dow) / len(same_dow))
    recent = base.order_by("-date")[:7]
    avg = recent.aggregate(a=Avg("headcount"))["a"] if recent else None
    return round(avg) if avg else None


def plan_for_date(provider, target_date):
    """Predict every (item, meal) combination that has history. Returns (saved, skipped)."""
    combos = (
        ConsumptionRecord.objects.filter(provider=provider)
        .values_list("food_item_id", "meal_type").distinct()
    )
    from inventory.models import FoodItem

    items = {i.pk: i for i in FoodItem.objects.filter(provider=provider)}
    saved, skipped = [], []
    for item_id, meal in sorted(combos, key=lambda c: (c[1], items[c[0]].name)):
        item = items[item_id]
        headcount = typical_headcount(provider, item, meal, target_date)
        if not headcount:
            skipped.append((item, meal))
            continue
        try:
            saved.append(make_prediction(provider, item, meal, target_date, headcount))
        except InsufficientData:
            skipped.append((item, meal))
    return saved, skipped


def backfill_predictions(provider, days=14):
    """Walk-forward predictions for the most recent `days` of history, with actuals attached.
    Gives the 'predicted vs actual' charts something to show from the first launch."""
    last = ConsumptionRecord.objects.filter(provider=provider).order_by("-date").values_list("date", flat=True).first()
    if last is None:
        return 0
    start = last - timedelta(days=days - 1)
    count = 0
    for rec in ConsumptionRecord.objects.filter(provider=provider, date__gte=start).select_related("food_item"):
        try:
            make_prediction(
                provider, rec.food_item, rec.meal_type, rec.date, rec.headcount,
                rec.is_holiday, rec.is_exam, rec.is_event,
            )
            count += 1
        except InsufficientData:
            continue
    return count


def accuracy_summary(provider, days=30):
    since = timezone.localdate() - timedelta(days=days)
    rows = list(
        Prediction.objects.filter(provider=provider, actual_qty__isnull=False, target_date__gte=since)
    )
    if not rows:
        return None
    errors = [float(r.predicted_qty - r.actual_qty) for r in rows]
    pcts = [r.pct_error for r in rows if r.pct_error is not None]
    return {
        "count": len(rows),
        "mae": sum(abs(e) for e in errors) / len(errors),
        "bias": sum(errors) / len(errors),
        "mape": sum(pcts) / len(pcts) if pcts else None,
    }
