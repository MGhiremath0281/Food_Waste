from django import forms
from django.utils import timezone

from core.forms import BootstrapFormMixin, datetime_local_widget, DATETIME_LOCAL_FORMAT
from inventory.models import FoodItem

from .models import Donation


class DonationForm(BootstrapFormMixin, forms.ModelForm):
    item_name = forms.CharField(max_length=150, required=False, help_text="Defaults to the menu item's name.")
    safe_until = forms.DateTimeField(
        widget=datetime_local_widget(), input_formats=[DATETIME_LOCAL_FORMAT, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
        help_text="Latest time the food is safe to eat.",
    )

    class Meta:
        model = Donation
        fields = [
            "food_item", "item_name", "quantity", "unit", "estimated_meals",
            "unit_cost", "pickup_address", "safe_until",
        ]
        widgets = {"pickup_address": forms.Textarea(attrs={"rows": 2})}

    def __init__(self, *args, provider=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["food_item"].queryset = FoodItem.objects.filter(provider=provider)
        self.fields["food_item"].required = False
        self.fields["unit_cost"].required = False
        if provider and not self.instance.pk:
            self.fields["pickup_address"].initial = provider.address

    def clean_safe_until(self):
        value = self.cleaned_data["safe_until"]
        if value <= timezone.now():
            raise forms.ValidationError("'Safe to eat until' must be in the future.")
        return value

    def clean(self):
        cleaned = super().clean()
        item = cleaned.get("food_item")
        if not cleaned.get("item_name"):
            if item:
                cleaned["item_name"] = item.name
            else:
                self.add_error("item_name", "Enter a name or pick a menu item.")
        if item:
            if cleaned.get("unit_cost") in (None, ""):
                cleaned["unit_cost"] = item.cost_per_unit
        elif cleaned.get("unit_cost") in (None, ""):
            cleaned["unit_cost"] = 0
        return cleaned


class RequestForm(BootstrapFormMixin, forms.Form):
    message = forms.CharField(max_length=300, required=False, label="Message to provider (optional)")
