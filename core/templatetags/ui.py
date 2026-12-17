from django import template

register = template.Library()

BADGES = {
    "AVAILABLE": "success",
    "REQUESTED": "warning text-dark",
    "ACCEPTED": "primary",
    "COLLECTED": "dark",
    "EXPIRED": "danger",
    "PENDING": "warning text-dark",
    "APPROVED": "success",
    "REJECTED": "danger",
    "CANCELLED": "secondary",
    "RANDOM_FOREST": "primary",
    "MOVING_AVERAGE": "secondary",
}


@register.filter
def badge(value):
    return BADGES.get(str(value), "secondary")


@register.filter
def money(value):
    try:
        return f"₹{float(value):,.2f}"
    except (TypeError, ValueError):
        return "₹0.00"


@register.filter
def num(value):
    try:
        return f"{float(value):,.2f}".rstrip("0").rstrip(".")
    except (TypeError, ValueError):
        return value
