from datetime import timedelta

from django.contrib import messages
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.permissions import admin_required, provider_required, role_required
from core.utils import paginate, query_without_page
from inventory.models import FoodItem

from . import services
from .forms import PredictForm, SettingsForm
from .ml.predictor import InsufficientData, load_bundle, make_prediction
from .ml.train import TrainingError, train_model
from .models import ConsumptionRecord, ModelRun, Prediction, PredictionSetting


@provider_required
def predict(request):
    tomorrow = timezone.localdate() + timedelta(days=1)
    form = PredictForm(request.POST or None, provider=request.provider, initial={"target_date": tomorrow})
    result, history = None, []
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        try:
            result = make_prediction(
                request.provider, d["food_item"], d["meal_type"], d["target_date"],
                d["expected_headcount"], d["is_holiday"], d["is_exam"], d["is_event"],
            )
            history = list(
                ConsumptionRecord.objects.filter(
                    provider=request.provider, food_item=d["food_item"],
                    meal_type=d["meal_type"], date__lt=d["target_date"],
                ).order_by("-date")[:7]
            )
        except InsufficientData as exc:
            form.add_error(None, str(exc) + " Log some waste/consumption first.")
    return render(
        request,
        "prediction/predict.html",
        {"form": form, "result": result, "history": history, "model_ready": load_bundle() is not None},
    )


@provider_required
def plan(request):
    tomorrow = timezone.localdate() + timedelta(days=1)
    if request.method == "POST":
        saved, skipped = services.plan_for_date(request.provider, tomorrow)
        messages.success(request, f"Generated {len(saved)} predictions for {tomorrow:%d %b %Y}.")
        if skipped:
            messages.info(request, f"{len(skipped)} item/meal combinations had no usable history.")
        return redirect("prediction:plan")
    preds = Prediction.objects.filter(provider=request.provider, target_date=tomorrow).select_related("food_item")
    return render(request, "prediction/plan.html", {"predictions": preds, "date": tomorrow})


@provider_required
def history(request):
    qs = Prediction.objects.filter(provider=request.provider).select_related("food_item")
    item_id = request.GET.get("item", "")
    if item_id.isdigit():
        qs = qs.filter(food_item_id=int(item_id))
    only_actual = request.GET.get("evaluated") == "1"
    if only_actual:
        qs = qs.filter(actual_qty__isnull=False)
    return render(
        request,
        "prediction/history.html",
        {
            "page": paginate(request, qs, 20),
            "items": FoodItem.objects.filter(provider=request.provider),
            "item_id": item_id,
            "only_actual": only_actual,
            "summary": services.accuracy_summary(request.provider),
            "qs": query_without_page(request),
        },
    )


@role_required("ADMIN", "PROVIDER")
def model_info(request):
    runs = ModelRun.objects.all()[:10]
    latest = runs[0] if runs else None
    return render(
        request,
        "prediction/model_info.html",
        {"runs": runs, "latest": latest, "model_ready": load_bundle() is not None},
    )


@admin_required
@require_POST
def retrain(request):
    try:
        run = train_model()
        messages.success(
            request, f"Model retrained. Random Forest MAE {run.rf_mae:.2f} vs baseline {run.base_mae:.2f}."
        )
    except TrainingError as exc:
        messages.error(request, f"Training skipped: {exc}")
    return redirect("prediction:model_info")


@provider_required
def settings_view(request):
    setting = PredictionSetting.for_provider(request.provider)
    form = SettingsForm(request.POST or None, instance=setting)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Settings saved.")
        return redirect("prediction:settings")
    return render(
        request,
        "partials/form_page.html",
        {"form": form, "title": "Prediction & alert settings", "cancel_url": "dashboard:home"},
    )
