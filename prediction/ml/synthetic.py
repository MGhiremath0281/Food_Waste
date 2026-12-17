"""Synthetic data generator.

*** ALL DATA PRODUCED HERE IS SYNTHETIC (randomly generated, not real consumption). ***
Rows are flagged ``is_synthetic=True`` and the UI shows a banner whenever the model was
trained on them. The generator bakes in realistic structure so the model has something to learn:
weekday/weekend rhythm, holidays (mess nearly empty), exam weeks (more late-night snacks/tea),
campus events (extra crowd), per-item serving sizes, noise, and over-preparation of leftovers.
"""
from datetime import timedelta
from decimal import Decimal

import numpy as np
from django.db import transaction
from django.utils import timezone

from inventory.models import FoodItem
from prediction.models import ConsumptionRecord
from waste.models import WasteLog

# name, unit, cost per unit (INR), per-head quantity, {meal: share of diners who take it}
MENU = [
    ("Rice", "kg", "55.00", 0.15, {"LUNCH": 0.85, "DINNER": 0.60}),
    ("Dal", "kg", "110.00", 0.08, {"LUNCH": 0.80, "DINNER": 0.55}),
    ("Chapati", "pcs", "6.00", 2.5, {"LUNCH": 0.60, "DINNER": 0.80}),
    ("Mixed Veg Curry", "kg", "90.00", 0.10, {"LUNCH": 0.75, "DINNER": 0.70}),
    ("Idli", "pcs", "8.00", 3.0, {"BREAKFAST": 0.50}),
    ("Poha", "kg", "70.00", 0.12, {"BREAKFAST": 0.30}),
    ("Samosa", "pcs", "12.00", 1.5, {"SNACKS": 0.60}),
    ("Tea", "l", "40.00", 0.15, {"SNACKS": 0.80, "BREAKFAST": 0.70}),
]
MEAL_SHARE = {"BREAKFAST": 0.55, "LUNCH": 1.0, "SNACKS": 0.50, "DINNER": 0.85}
WEEKDAY_FACTOR = [1.0, 1.0, 1.0, 1.0, 0.95, 0.70, 0.55]  # Mon..Sun
BASE_HEADCOUNT = {"CANTEEN": 420, "HOSTEL": 320, "RESTAURANT": 220, "HOTEL": 180}
FIXED_HOLIDAYS = {(1, 1), (1, 26), (8, 15), (10, 2), (12, 25)}


def ensure_menu(provider):
    items = {}
    for name, unit, cost, _per_head, _meals in MENU:
        item, _ = FoodItem.objects.get_or_create(
            provider=provider, name=name, defaults={"unit": unit, "cost_per_unit": Decimal(cost)}
        )
        items[name] = item
    return items


def _calendar(rng, dates):
    """Return (holidays, exam_days, event_days) as sets of dates."""
    holidays = {d for d in dates if (d.month, d.day) in FIXED_HOLIDAYS}
    weekdays = [d for d in dates if d.weekday() < 5]
    holidays |= set(rng.choice(weekdays, size=min(8, len(weekdays)), replace=False))
    exam_days = set()
    for anchor in (int(len(dates) * 0.30), int(len(dates) * 0.72)):  # two exam windows
        exam_days |= {d for d in dates[anchor : anchor + 14] if d.weekday() < 6}
    event_pool = [d for d in weekdays if d not in holidays and d not in exam_days]
    event_days = set(rng.choice(event_pool, size=min(14, len(event_pool)), replace=False))
    return holidays, exam_days, event_days


def delete_synthetic(provider):
    WasteLog.objects.filter(provider=provider, is_synthetic=True).delete()
    ConsumptionRecord.objects.filter(provider=provider, is_synthetic=True).delete()


@transaction.atomic
def generate(provider, days=365, end_date=None, seed=42, reset=False):
    """Create ``days`` of SYNTHETIC consumption + waste history ending at ``end_date``
    (default: yesterday). Returns the number of consumption rows created."""
    if reset:
        delete_synthetic(provider)
    rng = np.random.default_rng(seed)
    end_date = end_date or (timezone.localdate() - timedelta(days=1))
    dates = [end_date - timedelta(days=i) for i in range(days - 1, -1, -1)]
    holidays, exam_days, event_days = _calendar(rng, dates)
    base = BASE_HEADCOUNT.get(provider.org_type, 300)
    items = ensure_menu(provider)

    consumption, logs = [], []
    for day in dates:
        is_holiday, is_exam, is_event = day in holidays, day in exam_days, day in event_days
        for meal, meal_share in MEAL_SHARE.items():
            factor = WEEKDAY_FACTOR[day.weekday()]
            if is_holiday:
                factor *= 0.35
            if is_exam:
                factor *= 1.25 if meal == "SNACKS" else 1.08
            if is_event:
                factor *= 1.30
            headcount = max(5, int(round(base * meal_share * factor * rng.normal(1.0, 0.05))))
            for name, _unit, _cost, per_head, meals in MENU:
                if meal not in meals:
                    continue
                item = items[name]
                consumed = headcount * meals[meal] * per_head * rng.normal(1.0, 0.06)
                consumed = Decimal(str(round(max(consumed, 0.1), 2)))
                over = rng.uniform(0.05, 0.30) + (0.15 if is_holiday else 0.0)
                prepared = (consumed * Decimal(str(round(1 + over, 4)))).quantize(Decimal("0.01"))
                leftover = prepared - consumed
                donated = Decimal("0.00")
                if meal in ("LUNCH", "DINNER") and rng.random() < 0.25:
                    donated = (leftover * Decimal(str(round(rng.uniform(0.3, 0.6), 2)))).quantize(
                        Decimal("0.01")
                    )
                common = dict(
                    provider=provider, food_item=item, date=day, meal_type=meal,
                    headcount=headcount, is_holiday=is_holiday, is_exam=is_exam, is_event=is_event,
                    prepared_qty=prepared, consumed_qty=consumed, is_synthetic=True,
                )
                consumption.append(ConsumptionRecord(**common))
                logs.append(
                    WasteLog(
                        **common, leftover_qty=leftover, donated_qty=donated,
                        wasted_qty=max(leftover - donated, Decimal("0")), unit_cost=item.cost_per_unit,
                    )
                )
    ConsumptionRecord.objects.bulk_create(consumption, batch_size=1000, ignore_conflicts=True)
    WasteLog.objects.bulk_create(logs, batch_size=1000, ignore_conflicts=True)
    return len(consumption)
