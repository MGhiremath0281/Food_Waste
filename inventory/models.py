from datetime import timedelta
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models
from django.utils import timezone

from accounts.models import ProviderProfile
from core.models import TimeStampedModel

ZERO = Decimal("0")


class FoodItem(TimeStampedModel):
    """A dish / menu item the provider prepares (rice, dal, idli ...). One unit per item."""

    class Unit(models.TextChoices):
        KG = "kg", "kg"
        LITRE = "l", "litre"
        PIECE = "pcs", "pieces"
        PORTION = "portion", "portions"

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="food_items")
    name = models.CharField(max_length=100)
    unit = models.CharField(max_length=10, choices=Unit.choices, default=Unit.KG)
    cost_per_unit = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)], default=ZERO
    )

    class Meta:
        ordering = ["name"]
        constraints = [
            models.UniqueConstraint(fields=["provider", "name"], name="uniq_fooditem_provider_name")
        ]

    def __str__(self):
        return f"{self.name} ({self.unit})"


class Ingredient(TimeStampedModel):
    class Unit(models.TextChoices):
        KG = "kg", "kg"
        G = "g", "g"
        LITRE = "l", "litre"
        ML = "ml", "ml"
        PIECE = "pcs", "pieces"
        PACK = "pack", "packs"

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="ingredients")
    name = models.CharField(max_length=100)
    quantity = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)])
    unit = models.CharField(max_length=6, choices=Unit.choices, default=Unit.KG)
    cost_per_unit = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)])
    purchase_date = models.DateField()
    expiry_date = models.DateField()
    low_stock_threshold = models.DecimalField(
        max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)], default=ZERO,
        help_text="Warn when the remaining quantity is at or below this level.",
    )

    class Meta:
        ordering = ["expiry_date", "purchase_date", "name"]  # FEFO by default
        indexes = [models.Index(fields=["provider", "expiry_date"])]

    def clean(self):
        super().clean()
        if self.purchase_date and self.expiry_date and self.expiry_date < self.purchase_date:
            raise ValidationError({"expiry_date": "Expiry date cannot be before the purchase date."})

    @property
    def days_to_expiry(self):
        return (self.expiry_date - timezone.localdate()).days

    @property
    def is_expired(self):
        return self.days_to_expiry < 0

    @property
    def is_low_stock(self):
        return self.quantity <= self.low_stock_threshold

    @property
    def stock_value(self):
        return self.quantity * self.cost_per_unit

    def is_expiring_within(self, days):
        return 0 <= self.days_to_expiry <= days

    def __str__(self):
        return f"{self.name} ({self.quantity} {self.unit}, exp {self.expiry_date})"
