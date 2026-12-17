from django import forms
from django.utils import timezone

from core.forms import BootstrapFormMixin
from inventory.models import FoodItem

from .models import WasteLog


class WasteLogForm(BootstrapFormMixin, forms.ModelForm):
    leftover_qty = forms.DecimalField(
        max_digits=10, decimal_places=2, min_value=0, required=False,
        help_text="Leave blank to use prepared - consumed.",
    )

    class Meta:
        model = WasteLog
        fields = [
            "date", "meal_type", "food_item", "headcount",
            "is_holiday", "is_exam", "is_event",
            "prepared_qty", "consumed_qty", "leftover_qty", "donated_qty",
        ]
        widgets = {"date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")}

    def __init__(self, *args, provider=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.provider = provider
        self.fields["food_item"].queryset = FoodItem.objects.filter(provider=provider)
        if not self.instance.pk:
            self.fields["date"].initial = timezone.localdate()

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date > timezone.localdate():
            raise forms.ValidationError("You cannot log waste for a future date.")
        return date

    def clean(self):
        cleaned = super().clean()
        prepared, consumed = cleaned.get("prepared_qty"), cleaned.get("consumed_qty")
        if prepared is not None and consumed is not None:
            if consumed > prepared:
                self.add_error("consumed_qty", "Consumed cannot exceed prepared.")
            elif cleaned.get("leftover_qty") in (None, ""):
                cleaned["leftover_qty"] = prepared - consumed
        # copy cleaned values to the instance so model.clean() sees the computed leftover
        if cleaned.get("leftover_qty") is not None:
            self.instance.leftover_qty = cleaned["leftover_qty"]
        item, date, meal = cleaned.get("food_item"), cleaned.get("date"), cleaned.get("meal_type")
        if item and date and meal:
            dup = WasteLog.objects.filter(
                provider=self.provider, food_item=item, date=date, meal_type=meal
            )
            if self.instance.pk:
                dup = dup.exclude(pk=self.instance.pk)
            if dup.exists():
                raise forms.ValidationError(
                    "A log for this item, meal and date already exists. Edit that entry instead."
                )
        return cleaned
