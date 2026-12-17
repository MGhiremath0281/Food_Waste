from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models

from accounts.models import ProviderProfile
from core.models import TimeStampedModel
from inventory.models import FoodItem


class MealType(models.TextChoices):
    BREAKFAST = "BREAKFAST", "Breakfast"
    LUNCH = "LUNCH", "Lunch"
    SNACKS = "SNACKS", "Snacks"
    DINNER = "DINNER", "Dinner"


class PredictionSetting(TimeStampedModel):
    provider = models.OneToOneField(
        ProviderProfile, on_delete=models.CASCADE, related_name="prediction_setting"
    )
    safety_buffer_pct = models.DecimalField(
        "Safety buffer (%)", max_digits=5, decimal_places=2, default=Decimal("10"),
        validators=[MinValueValidator(0), MaxValueValidator(100)],
        help_text="Extra percentage added on top of the predicted quantity.",
    )
    min_history_days = models.PositiveSmallIntegerField(
        "Minimum history (days)", default=14,
        validators=[MinValueValidator(7), MaxValueValidator(365)],
        help_text="Below this much history for an item + meal, the 7-day moving average is used.",
    )
    expiry_alert_days = models.PositiveSmallIntegerField(
        "Expiry alert window (days)", default=3,
        validators=[MinValueValidator(1), MaxValueValidator(30)],
    )

    @classmethod
    def for_provider(cls, provider):
        obj, _ = cls.objects.get_or_create(
            provider=provider,
            defaults={
                "safety_buffer_pct": Decimal(str(settings.SAFETY_BUFFER_PCT)),
                "min_history_days": settings.MIN_HISTORY_DAYS,
                "expiry_alert_days": settings.EXPIRY_ALERT_DAYS,
            },
        )
        return obj

    def __str__(self):
        return f"Settings for {self.provider}"


class ConsumptionRecord(TimeStampedModel):
    """One observed (item, meal, day): the training data for the demand model."""

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="consumption")
    food_item = models.ForeignKey(FoodItem, on_delete=models.PROTECT, related_name="consumption")
    date = models.DateField()
    meal_type = models.CharField(max_length=10, choices=MealType.choices)
    headcount = models.PositiveIntegerField()
    is_holiday = models.BooleanField(default=False)
    is_exam = models.BooleanField(default=False)
    is_event = models.BooleanField(default=False)
    prepared_qty = models.DecimalField(max_digits=10, decimal_places=2, default=Decimal("0"))
    consumed_qty = models.DecimalField(max_digits=10, decimal_places=2)
    is_synthetic = models.BooleanField(default=False, help_text="Generated demo data, not real.")

    class Meta:
        ordering = ["-date", "meal_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "food_item", "date", "meal_type"], name="uniq_consumption_key"
            )
        ]
        indexes = [models.Index(fields=["provider", "food_item", "meal_type", "date"])]

    def __str__(self):
        return f"{self.food_item.name} {self.meal_type} {self.date}: {self.consumed_qty}"


class ModelRun(models.Model):
    trained_at = models.DateTimeField(auto_now_add=True)
    n_train = models.PositiveIntegerField()
    n_test = models.PositiveIntegerField()
    train_start = models.DateField()
    train_end = models.DateField()
    test_start = models.DateField()
    test_end = models.DateField()
    n_estimators = models.PositiveIntegerField(default=200)
    rf_mae = models.FloatField()
    rf_rmse = models.FloatField()
    rf_r2 = models.FloatField()
    base_mae = models.FloatField()
    base_rmse = models.FloatField()
    base_r2 = models.FloatField()
    artifact_path = models.CharField(max_length=300)
    includes_synthetic = models.BooleanField(default=False)

    class Meta:
        ordering = ["-trained_at"]

    @property
    def mae_improvement_pct(self):
        if not self.base_mae:
            return 0.0
        return (self.base_mae - self.rf_mae) / self.base_mae * 100

    def __str__(self):
        return f"ModelRun {self.pk} @ {self.trained_at:%Y-%m-%d %H:%M}"


class Prediction(TimeStampedModel):
    class Method(models.TextChoices):
        RANDOM_FOREST = "RANDOM_FOREST", "Random Forest"
        MOVING_AVERAGE = "MOVING_AVERAGE", "7-day moving average"

    provider = models.ForeignKey(ProviderProfile, on_delete=models.CASCADE, related_name="predictions")
    food_item = models.ForeignKey(FoodItem, on_delete=models.CASCADE, related_name="predictions")
    target_date = models.DateField()
    meal_type = models.CharField(max_length=10, choices=MealType.choices)
    expected_headcount = models.PositiveIntegerField()
    is_holiday = models.BooleanField(default=False)
    is_exam = models.BooleanField(default=False)
    is_event = models.BooleanField(default=False)
    predicted_qty = models.DecimalField(max_digits=10, decimal_places=2)
    buffer_pct = models.DecimalField(max_digits=5, decimal_places=2)
    recommended_qty = models.DecimalField(max_digits=10, decimal_places=2)
    method = models.CharField(max_length=15, choices=Method.choices)
    model_run = models.ForeignKey(ModelRun, null=True, blank=True, on_delete=models.SET_NULL)
    actual_qty = models.DecimalField(max_digits=10, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["-target_date", "meal_type"]
        constraints = [
            models.UniqueConstraint(
                fields=["provider", "food_item", "target_date", "meal_type"], name="uniq_prediction_key"
            )
        ]

    @property
    def abs_error(self):
        if self.actual_qty is None:
            return None
        return abs(self.predicted_qty - self.actual_qty)

    @property
    def pct_error(self):
        if self.actual_qty in (None, 0):
            return None
        return float(abs(self.predicted_qty - self.actual_qty) / self.actual_qty * 100)

    def __str__(self):
        return f"{self.food_item.name} {self.meal_type} {self.target_date}: {self.predicted_qty}"
