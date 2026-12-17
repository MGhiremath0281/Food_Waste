from django import forms
from django.utils import timezone

from core.forms import BootstrapFormMixin
from inventory.models import FoodItem

from .models import MealType, PredictionSetting


class PredictForm(BootstrapFormMixin, forms.Form):
    target_date = forms.DateField(
        label="Date", widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
    )
    meal_type = forms.ChoiceField(choices=MealType.choices)
    food_item = forms.ModelChoiceField(queryset=FoodItem.objects.none())
    expected_headcount = forms.IntegerField(min_value=1, max_value=100000)
    is_holiday = forms.BooleanField(required=False, label="Holiday")
    is_exam = forms.BooleanField(required=False, label="Exam period")
    is_event = forms.BooleanField(required=False, label="Special event")

    def __init__(self, *args, provider=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["food_item"].queryset = FoodItem.objects.filter(provider=provider)

    def clean_target_date(self):
        date = self.cleaned_data["target_date"]
        if date < timezone.localdate():
            raise forms.ValidationError("Choose today or a future date.")
        return date


class SettingsForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = PredictionSetting
        fields = ["safety_buffer_pct", "min_history_days", "expiry_alert_days"]
