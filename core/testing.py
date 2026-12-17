"""Small factories shared by the test-suites."""
from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from accounts.models import NGOProfile, ProviderProfile, User
from donation.models import Donation
from inventory.models import FoodItem


def make_provider(username="prov", org="Test Canteen"):
    user = User.objects.create_user(username, f"{username}@example.com", "pw-12345!", role="PROVIDER")
    return ProviderProfile.objects.create(user=user, org_name=org, org_type="CANTEEN", address="1 Main Rd")


def make_ngo(username="ngo", status="APPROVED", reg=None):
    user = User.objects.create_user(username, f"{username}@example.com", "pw-12345!", role="NGO")
    return NGOProfile.objects.create(
        user=user, org_name=f"NGO {username}", registration_no=reg or f"REG-{username}",
        address="2 Side St", approval_status=status,
    )


def make_admin(username="boss"):
    return User.objects.create_user(username, "boss@example.com", "pw-12345!", role="ADMIN")


def make_item(provider, name="Rice", unit="kg", cost="50"):
    return FoodItem.objects.create(provider=provider, name=name, unit=unit, cost_per_unit=Decimal(cost))


def make_donation(provider, hours=5, status="AVAILABLE", name="Surplus rice", **kw):
    return Donation.objects.create(
        provider=provider, item_name=name, quantity=Decimal("10"), unit="kg", estimated_meals=40,
        pickup_address="1 Main Rd", safe_until=timezone.now() + timedelta(hours=hours), status=status, **kw,
    )
