from decimal import Decimal

from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from accounts.models import NGOProfile, ProviderProfile
from core.models import TimeStampedModel
from inventory.models import FoodItem


class Donation(TimeStampedModel):
    class Status(models.TextChoices):
        AVAILABLE = "AVAILABLE", "Available"
        REQUESTED = "REQUESTED", "Requested"
        ACCEPTED = "ACCEPTED", "Accepted"
        COLLECTED = "COLLECTED", "Collected"
        EXPIRED = "EXPIRED", "Expired"

    ACTIVE = (Status.AVAILABLE, Status.REQUESTED, Status.ACCEPTED)

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="donations")
    food_item = models.ForeignKey(FoodItem, null=True, blank=True, on_delete=models.SET_NULL, related_name="donations")
    item_name = models.CharField(max_length=150)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(Decimal("0.01"))])
    unit = models.CharField(max_length=10, choices=FoodItem.Unit.choices, default=FoodItem.Unit.KG)
    estimated_meals = models.PositiveIntegerField(
        validators=[MinValueValidator(1)], help_text="Approximate number of meals/portions."
    )
    unit_cost = models.DecimalField(
        max_digits=10, decimal_places=2, default=Decimal("0"),
        help_text="Cost per unit, used to estimate savings.",
    )
    pickup_address = models.TextField()
    safe_until = models.DateTimeField(help_text="Food must be collected and eaten before this time.")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.AVAILABLE, db_index=True)
    claimed_by = models.ForeignKey(NGOProfile, null=True, blank=True, on_delete=models.SET_NULL, related_name="claimed_donations")
    version = models.PositiveIntegerField(default=0, help_text="Incremented on every claim (audit).")

    class Meta:
        ordering = ["safe_until"]
        indexes = [models.Index(fields=["status", "safe_until"])]

    @property
    def value(self):
        return self.quantity * self.unit_cost

    @property
    def is_lapsed(self):
        return self.safe_until <= timezone.now()

    def __str__(self):
        return f"{self.item_name} ({self.quantity} {self.unit}) - {self.status}"


class DonationRequest(models.Model):
    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ACCEPTED = "ACCEPTED", "Accepted"
        REJECTED = "REJECTED", "Rejected"
        CANCELLED = "CANCELLED", "Cancelled"

    donation = models.ForeignKey(Donation, on_delete=models.CASCADE, related_name="requests")
    ngo = models.ForeignKey(NGOProfile, on_delete=models.CASCADE, related_name="requests")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.PENDING)
    message = models.CharField(max_length=300, blank=True)
    requested_at = models.DateTimeField(auto_now_add=True)
    responded_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-requested_at"]
        indexes = [models.Index(fields=["donation", "status"])]

    def __str__(self):
        return f"{self.ngo} -> {self.donation_id} ({self.status})"
