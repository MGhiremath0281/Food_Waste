from decimal import Decimal

from django.core.exceptions import ValidationError
from django.core.validators import MinValueValidator
from django.db import models

from accounts.models import ProviderProfile
from core.models import TimeStampedModel
from inventory.models import FoodItem
from prediction.models import MealType

ZERO = Decimal("0")


class WasteLog(TimeStampedModel):
    """Daily log per (item, meal): prepared / consumed / leftover / donated."""

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="waste_logs")
    food_item = models.ForeignKey(FoodItem, on_delete=models.PROTECT, related_name="waste_logs")
    date = models.DateField()
    meal_type = models.CharField(max_length=10, choices=MealType.choices)
    headcount = models.PositiveIntegerField(validators=[MinValueValidator(1)])
    is_holiday = models.BooleanField(default=False)
    is_exam = models.BooleanField(default=False)
    is_event = models.BooleanField(default=False)
    prepared_qty = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)])
    consumed_qty = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)])
    leftover_qty = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(ZERO)])
    donated_qty = models.DecimalField(
        max_digits=10, decimal_places=2, default=ZERO, validators=[MinValueValidator(ZERO)]
    )
    wasted_qty = models.DecimalField(max_digits=10, decimal_places=2, default=ZERO, editable=False)
    unit_cost = models.DecimalField(
        max_digits=10, decimal_places=2, default=ZERO, editable=False,
        help_text="Cost per unit at the time of logging.",
    )
    is_synthetic = models.BooleanField(default=False, help_text="Generated demo data, not real.")

    class Meta:
        ordering = ["-date", "meal_type", "food_item__name"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "food_item", "date", "meal_type"], name="uniq_wastelog_key"
            )
        ]
        indexes = [models.Index(fields=["provider", "date"])]

    def clean(self):
        super().clean()
        errors = {}
        if None not in (self.prepared_qty, self.consumed_qty, self.leftover_qty):
            if self.consumed_qty + self.leftover_qty > self.prepared_qty + Decimal("0.005"):
                errors["leftover_qty"] = "Consumed + leftover cannot exceed the prepared quantity."
        if self.donated_qty is not None and self.leftover_qty is not None:
            if self.donated_qty > self.leftover_qty:
                errors["donated_qty"] = "Donated quantity cannot exceed the leftover quantity."
        if errors:
            raise ValidationError(errors)

    def save(self, *args, **kwargs):
        self.wasted_qty = max(self.leftover_qty - self.donated_qty, ZERO)
        if not self.unit_cost and self.food_item_id:
            self.unit_cost = self.food_item.cost_per_unit
        super().save(*args, **kwargs)

    @property
    def wasted_cost(self):
        return self.wasted_qty * self.unit_cost

    @property
    def waste_pct(self):
        if not self.prepared_qty:
            return 0.0
        return float(self.wasted_qty / self.prepared_qty * 100)

    def __str__(self):
        return f"{self.food_item.name} {self.meal_type} {self.date}"
