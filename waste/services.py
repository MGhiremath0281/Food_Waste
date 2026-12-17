from collections import OrderedDict
from datetime import timedelta
from decimal import Decimal

from django.db.models import DecimalField, ExpressionWrapper, F, Sum
from django.utils import timezone

from .models import WasteLog

MONEY = DecimalField(max_digits=14, decimal_places=2)


def _cost(field):
    return ExpressionWrapper(F(field) * F("unit_cost"), output_field=MONEY)


def totals(qs):
    agg = qs.aggregate(
        prepared_cost=Sum(_cost("prepared_qty")),
        consumed_cost=Sum(_cost("consumed_qty")),
        wasted_cost=Sum(_cost("wasted_qty")),
        donated_cost=Sum(_cost("donated_qty")),
    )
    out = {k: (v or Decimal("0")) for k, v in agg.items()}
    out["waste_pct"] = (
        float(out["wasted_cost"] / out["prepared_cost"] * 100) if out["prepared_cost"] else 0.0
    )
    return out


def daily_report(provider, date):
    logs = WasteLog.objects.filter(provider=provider, date=date).select_related("food_item")
    return {"logs": logs, "totals": totals(logs), "date": date}


def month_bounds(year, month):
    start = timezone.datetime(year, month, 1).date()
    nxt = timezone.datetime(year + (month == 12), (month % 12) + 1, 1).date()
    return start, nxt - timedelta(days=1)


def top_wasted(provider, start, end, limit=10):
    return list(
        WasteLog.objects.filter(provider=provider, date__range=(start, end))
        .values("food_item__name", "food_item__unit")
        .annotate(qty=Sum("wasted_qty"), cost=Sum(_cost("wasted_qty")))
        .filter(qty__gt=0)
        .order_by("-cost")[:limit]
    )


def daily_series(qs, start, end, field):
    """{date: cost} for every day in [start, end] (0 for days with no logs)."""
    rows = qs.filter(date__range=(start, end)).values("date").annotate(v=Sum(_cost(field)))
    by_day = {r["date"]: r["v"] or Decimal("0") for r in rows}
    series = OrderedDict()
    day = start
    while day <= end:
        series[day] = by_day.get(day, Decimal("0"))
        day += timedelta(days=1)
    return series


def monthly_report(provider, year, month):
    start, end = month_bounds(year, month)
    qs = WasteLog.objects.filter(provider=provider, date__range=(start, end))
    series = daily_series(qs, start, end, "wasted_qty")
    return {
        "start": start,
        "end": end,
        "totals": totals(qs),
        "labels": [d.strftime("%d %b") for d in series],
        "waste_cost": [float(v) for v in series.values()],
        "top": top_wasted(provider, start, end),
        "logs_count": qs.count(),
    }
