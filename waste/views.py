from datetime import date as date_cls
from datetime import datetime

from django.contrib import messages
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from core.permissions import provider_required
from core.utils import paginate, query_without_page
from prediction.services import sync_consumption, unsync_consumption

from . import services
from .forms import WasteLogForm
from .models import WasteLog


@provider_required
def log_list(request):
    qs = WasteLog.objects.filter(provider=request.provider).select_related("food_item")
    start, end = request.GET.get("from", ""), request.GET.get("to", "")
    try:
        if start:
            qs = qs.filter(date__gte=datetime.strptime(start, "%Y-%m-%d").date())
        if end:
            qs = qs.filter(date__lte=datetime.strptime(end, "%Y-%m-%d").date())
    except ValueError:
        messages.error(request, "Invalid date filter.")
    return render(
        request,
        "waste/log_list.html",
        {"page": paginate(request, qs, 20), "start": start, "end": end, "qs": query_without_page(request)},
    )


@provider_required
def log_create(request):
    form = WasteLogForm(request.POST or None, provider=request.provider)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            log = form.save(commit=False)
            log.provider = request.provider
            log.save()
            sync_consumption(log)
        messages.success(request, "Waste log saved.")
        return redirect("waste:log_list")
    return render(
        request,
        "waste/log_form.html",
        {"form": form, "title": "Log prepared / consumed / leftover", "cancel_url": "waste:log_list"},
    )


@provider_required
def log_update(request, pk):
    log = get_object_or_404(WasteLog, pk=pk, provider=request.provider)
    form = WasteLogForm(request.POST or None, instance=log, provider=request.provider)
    if request.method == "POST" and form.is_valid():
        with transaction.atomic():
            old_key = (log.food_item_id, log.date, log.meal_type)
            updated = form.save(commit=False)
            if (updated.food_item_id, updated.date, updated.meal_type) != old_key:
                unsync_consumption(request.provider, *old_key)
            updated.save()
            sync_consumption(updated)
        messages.success(request, "Waste log updated.")
        return redirect("waste:log_list")
    return render(
        request,
        "waste/log_form.html",
        {"form": form, "title": "Edit waste log", "cancel_url": "waste:log_list"},
    )


@provider_required
def log_delete(request, pk):
    log = get_object_or_404(WasteLog, pk=pk, provider=request.provider)
    if request.method == "POST":
        with transaction.atomic():
            unsync_consumption(request.provider, log.food_item_id, log.date, log.meal_type)
            log.delete()
        messages.success(request, "Waste log deleted.")
        return redirect("waste:log_list")
    return render(
        request, "partials/confirm_delete.html", {"object": log, "cancel_url": "waste:log_list"}
    )


@provider_required
def reports(request):
    mode = request.GET.get("mode", "monthly")
    today = timezone.localdate()
    ctx = {"mode": mode}
    if mode == "daily":
        try:
            day = datetime.strptime(request.GET.get("date", ""), "%Y-%m-%d").date()
        except ValueError:
            day = today
        ctx.update(report=services.daily_report(request.provider, day), date=day)
    else:
        mode = ctx["mode"] = "monthly"
        try:
            parsed = datetime.strptime(request.GET.get("month", ""), "%Y-%m")
            year, month = parsed.year, parsed.month
        except ValueError:
            year, month = today.year, today.month
        ctx.update(
            report=services.monthly_report(request.provider, year, month),
            month=f"{year:04d}-{month:02d}",
        )
    return render(request, "waste/reports.html", ctx)
