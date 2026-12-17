"""Expiry / stock logic. All functions are pure queries so they are easy to test."""
from datetime import timedelta

from django.db.models import F
from django.utils import timezone

from .models import Ingredient


def _base(provider, qs=None):
    return qs if qs is not None else Ingredient.objects.filter(provider=provider)


def expiring_soon(provider, days, qs=None, today=None):
    """In-stock items expiring from today up to `days` days ahead (expired items excluded)."""
    today = today or timezone.localdate()
    return _base(provider, qs).filter(
        quantity__gt=0, expiry_date__gte=today, expiry_date__lte=today + timedelta(days=days)
    ).order_by("expiry_date", "purchase_date")


def expired(provider, qs=None, today=None):
    today = today or timezone.localdate()
    return _base(provider, qs).filter(quantity__gt=0, expiry_date__lt=today).order_by("expiry_date")


def low_stock(provider, qs=None):
    return _base(provider, qs).filter(quantity__lte=F("low_stock_threshold")).order_by("name")


def fefo_order(provider, today=None):
    """Usable stock ordered First-Expired-First-Out (ties broken FIFO by purchase date)."""
    today = today or timezone.localdate()
    return Ingredient.objects.filter(
        provider=provider, quantity__gt=0, expiry_date__gte=today
    ).order_by("expiry_date", "purchase_date", "id")


def usage_suggestions(provider, days, today=None):
    """Human-readable FEFO advice for batches that should be used first."""
    today = today or timezone.localdate()
    suggestions = []
    for item in expiring_soon(provider, days, today=today):
        left = (item.expiry_date - today).days
        when = "today" if left == 0 else f"in {left} day{'s' if left != 1 else ''}"
        suggestions.append(
            {
                "ingredient": item,
                "days_left": left,
                "text": f"Use {item.name} first (FEFO): {item.quantity} {item.unit} expires {when}.",
            }
        )
    return suggestions


def value_at_risk(provider, days, today=None):
    items = list(expiring_soon(provider, days, today=today)) + list(expired(provider, today=today))
    return sum((i.stock_value for i in items), start=0)
