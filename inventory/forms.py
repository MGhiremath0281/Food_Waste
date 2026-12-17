from django import forms

from core.forms import DATE_WIDGET, BootstrapFormMixin

from .models import FoodItem, Ingredient


class IngredientForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = Ingredient
        fields = [
            "name", "quantity", "unit", "cost_per_unit",
            "purchase_date", "expiry_date", "low_stock_threshold",
        ]
        widgets = {
            "purchase_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "expiry_date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        }


class FoodItemForm(BootstrapFormMixin, forms.ModelForm):
    class Meta:
        model = FoodItem
        fields = ["name", "unit", "cost_per_unit"]

    def __init__(self, *args, provider=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.provider = provider

    def clean_name(self):
        name = self.cleaned_data["name"].strip()
        qs = FoodItem.objects.filter(provider=self.provider, name__iexact=name)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("You already have a menu item with this name.")
        return name
