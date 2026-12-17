from django.contrib import messages
from django.db.models import ProtectedError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from core.permissions import provider_required
from core.utils import paginate, query_without_page
from prediction.models import PredictionSetting

from . import services
from .forms import FoodItemForm, IngredientForm
from .models import FoodItem, Ingredient


@provider_required
def ingredient_list(request):
    provider = request.provider
    days = PredictionSetting.for_provider(provider).expiry_alert_days
    qs = Ingredient.objects.filter(provider=provider)
    q = request.GET.get("q", "").strip()
    flt = request.GET.get("filter", "all")
    if q:
        qs = qs.filter(name__icontains=q)
    if flt == "expiring":
        qs = services.expiring_soon(provider, days, qs=qs)
    elif flt == "expired":
        qs = services.expired(provider, qs=qs)
    elif flt == "low":
        qs = services.low_stock(provider, qs=qs)
    return render(
        request,
        "inventory/ingredient_list.html",
        {
            "page": paginate(request, qs),
            "q": q,
            "filter": flt,
            "days": days,
            "qs": query_without_page(request),
        },
    )


@provider_required
def ingredient_create(request):
    form = IngredientForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.provider = request.provider
        obj.save()
        messages.success(request, f"{obj.name} added to inventory.")
        return redirect("inventory:ingredient_list")
    return render(
        request,
        "partials/form_page.html",
        {"form": form, "title": "Add ingredient", "cancel_url": "inventory:ingredient_list"},
    )


@provider_required
def ingredient_update(request, pk):
    obj = get_object_or_404(Ingredient, pk=pk, provider=request.provider)
    form = IngredientForm(request.POST or None, instance=obj)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{obj.name} updated.")
        return redirect("inventory:ingredient_list")
    return render(
        request,
        "partials/form_page.html",
        {"form": form, "title": f"Edit {obj.name}", "cancel_url": "inventory:ingredient_list"},
    )


@provider_required
def ingredient_delete(request, pk):
    obj = get_object_or_404(Ingredient, pk=pk, provider=request.provider)
    if request.method == "POST":
        name = obj.name
        obj.delete()
        messages.success(request, f"{name} deleted.")
        return redirect("inventory:ingredient_list")
    return render(
        request,
        "partials/confirm_delete.html",
        {"object": obj, "cancel_url": "inventory:ingredient_list"},
    )


@provider_required
def expiry_alerts(request):
    provider = request.provider
    days = PredictionSetting.for_provider(provider).expiry_alert_days
    return render(
        request,
        "inventory/expiry_alerts.html",
        {
            "days": days,
            "expiring": services.expiring_soon(provider, days),
            "expired": services.expired(provider),
            "low_stock": services.low_stock(provider),
            "suggestions": services.usage_suggestions(provider, days),
            "fefo": services.fefo_order(provider)[:15],
            "at_risk": services.value_at_risk(provider, days),
        },
    )


@provider_required
def fooditem_list(request):
    items = FoodItem.objects.filter(provider=request.provider)
    return render(request, "inventory/fooditem_list.html", {"items": items})


@provider_required
def fooditem_create(request):
    form = FoodItemForm(request.POST or None, provider=request.provider)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.provider = request.provider
        obj.save()
        messages.success(request, f"{obj.name} added to your menu.")
        return redirect("inventory:fooditem_list")
    return render(
        request,
        "partials/form_page.html",
        {"form": form, "title": "Add menu item", "cancel_url": "inventory:fooditem_list"},
    )


@provider_required
def fooditem_update(request, pk):
    obj = get_object_or_404(FoodItem, pk=pk, provider=request.provider)
    form = FoodItemForm(request.POST or None, instance=obj, provider=request.provider)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, f"{obj.name} updated.")
        return redirect("inventory:fooditem_list")
    return render(
        request,
        "partials/form_page.html",
        {"form": form, "title": f"Edit {obj.name}", "cancel_url": "inventory:fooditem_list"},
    )


@provider_required
def fooditem_delete(request, pk):
    obj = get_object_or_404(FoodItem, pk=pk, provider=request.provider)
    if request.method == "POST":
        try:
            obj.delete()
            messages.success(request, "Menu item deleted.")
        except ProtectedError:
            messages.error(
                request, "This item has consumption/waste history and cannot be deleted."
            )
        return redirect("inventory:fooditem_list")
    return render(
        request,
        "partials/confirm_delete.html",
        {"object": obj, "cancel_url": "inventory:fooditem_list"},
    )
