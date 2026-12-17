"""Aggregations for the three role dashboards. Money values are used for cross-item charts
because items have different units (kg / pcs / litres)."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, DecimalField, ExpressionWrapper, F, Sum
from django.utils import timezone

from accounts.models import NGOProfile, ProviderProfile, User
from donation.models import Donation
from inventory import services as inv
from inventory.models import FoodItem
from prediction.models import ModelRun, Prediction, PredictionSetting
from waste import services as waste_services
from waste.models import WasteLog

ZERO = Decimal("0")
MONEY = DecimalField(max_digits=14, decimal_places=2)


def _f(value):
    return float(value or 0)


def _trend(qs, start, end):
    consumed = waste_services.daily_series(qs, start, end, "consumed_qty")
    wasted = waste_services.daily_series(qs, start, end, "wasted_qty")
    return {
        "labels": [d.strftime("%d %b") for d in consumed],
        "consumption": [_f(v) for v in consumed.values()],
        "waste": [_f(v) for v in wasted.values()],
    }


def _donation_stats(qs):
    collected = qs.filter(status=Donation.Status.COLLECTED)
    agg = collected.aggregate(
        meals=Sum("estimated_meals"),
        value=Sum(ExpressionWrapper(F("quantity") * F("unit_cost"), output_field=MONEY)),
    )
    return {
        "meals": agg["meals"] or 0,
        "savings": agg["value"] or ZERO,
        "collected": collected.count(),
        "by_status": {r["status"]: r["n"] for r in qs.values("status").annotate(n=Count("id"))},
    }


def _predicted_vs_actual(provider_qs, item_id=None, days=14):
    """Per-day predicted vs actual quantity for one item (summed across meals)."""
    since = timezone.localdate() - timedelta(days=days * 3)
    base = Prediction.objects.filter(provider_id__in=provider_qs, actual_qty__isnull=False, target_date__gte=since)
    if item_id is None:
        top = base.values("food_item_id").annotate(n=Count("id")).order_by("-n").first()
        item_id = top["food_item_id"] if top else None
    if item_id is None:
        return {"labels": [], "predicted": [], "actual": [], "item": None, "unit": ""}
    rows = (
        base.filter(food_item_id=item_id).values("target_date")
        .annotate(p=Sum("predicted_qty"), a=Sum("actual_qty")).order_by("-target_date")[:days]
    )
    rows = list(reversed(list(rows)))
    item = FoodItem.objects.get(pk=item_id)
    return {
        "labels": [r["target_date"].strftime("%d %b") for r in rows],
        "predicted": [_f(r["p"]) for r in rows],
        "actual": [_f(r["a"]) for r in rows],
        "item": item.name, "unit": item.unit,
    }


def _top_wasted_all(qs, start, end, limit=7):
    rows = (
        qs.filter(date__range=(start, end)).values("food_item__name")
        .annotate(cost=Sum(ExpressionWrapper(F("wasted_qty") * F("unit_cost"), output_field=MONEY)))
        .filter(cost__gt=0).order_by("-cost")[:limit]
    )
    return {"labels": [r["food_item__name"] for r in rows], "values": [_f(r["cost"]) for r in rows]}


def provider_data(provider, item_id=None, days=30):
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    prev_start = start - timedelta(days=days)
    logs = WasteLog.objects.filter(provider=provider)
    setting = PredictionSetting.for_provider(provider)
    cur = waste_services.totals(logs.filter(date__range=(start, today)))
    prev = waste_services.totals(logs.filter(date__range=(prev_start, start - timedelta(days=1))))
    dstats = _donation_stats(Donation.objects.filter(provider=provider))
    expiring = list(inv.expiring_soon(provider, setting.expiry_alert_days)[:6])
    expired = inv.expired(provider)
    low = inv.low_stock(provider)
    change = None
    if prev["wasted_cost"]:
        change = float((cur["wasted_cost"] - prev["wasted_cost"]) / prev["wasted_cost"] * 100)
    return {
        "days": days,
        "kpis": {
            "waste_cost": cur["wasted_cost"], "waste_pct": cur["waste_pct"], "waste_change": change,
            "meals_donated": dstats["meals"], "savings": dstats["savings"],
            "pending_requests": Donation.objects.filter(provider=provider, status=Donation.Status.REQUESTED).count(),
        },
        "alerts": {
            "expiring": expiring, "expiring_count": inv.expiring_soon(provider, setting.expiry_alert_days).count(),
            "expired_count": expired.count(), "low_count": low.count(), "days": setting.expiry_alert_days,
            "suggestions": inv.usage_suggestions(provider, setting.expiry_alert_days)[:3],
        },
        "charts": {
            "trend": _trend(logs, start, today),
            "pva": _predicted_vs_actual([provider.pk], item_id),
            "top": _top_wasted_all(logs, start, today),
        },
        "items": FoodItem.objects.filter(provider=provider),
        "tomorrow_predictions": Prediction.objects.filter(
            provider=provider, target_date=today + timedelta(days=1)
        ).select_related("food_item")[:8],
    }


def admin_data(item_id=None, days=30):
    today = timezone.localdate()
    start = today - timedelta(days=days - 1)
    logs = WasteLog.objects.all()
    cur = waste_services.totals(logs.filter(date__range=(start, today)))
    dstats = _donation_stats(Donation.objects.all())
    provider_ids = list(ProviderProfile.objects.values_list("pk", flat=True))
    return {
        "days": days,
        "counts": {
            "users": User.objects.count(),
            "providers": ProviderProfile.objects.count(),
            "ngos": NGOProfile.objects.filter(approval_status="APPROVED").count(),
            "pending_ngos": NGOProfile.objects.filter(approval_status="PENDING").count(),
        },
        "kpis": {
            "waste_cost": cur["wasted_cost"], "waste_pct": cur["waste_pct"],
            "meals_donated": dstats["meals"], "savings": dstats["savings"],
        },
        "donation_status": dstats["by_status"],
        "pending_ngos": NGOProfile.objects.filter(approval_status="PENDING").select_related("user")[:8],
        "latest_run": ModelRun.objects.first(),
        "charts": {
            "trend": _trend(logs, start, today),
            "pva": _predicted_vs_actual(provider_ids, item_id),
            "top": _top_wasted_all(logs, start, today),
        },
        "items": FoodItem.objects.all()[:50],
    }


def ngo_data(ngo):
    mine = Donation.objects.filter(claimed_by=ngo)
    dstats = _donation_stats(mine)
    now = timezone.now()
    available = Donation.objects.filter(status=Donation.Status.AVAILABLE, safe_until__gt=now)
    return {
        "approved": ngo.approval_status == "APPROVED",
        "status": ngo.approval_status,
        "available_count": available.count(),
        "available": available.select_related("provider")[:5],
        "by_status": dstats["by_status"],
        "meals_collected": dstats["meals"],
        "collected": dstats["collected"],
        "recent": mine.select_related("provider").order_by("-updated_at")[:5],
    }
