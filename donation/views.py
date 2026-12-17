from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.permissions import admin_required, approved_ngo_required, provider_required
from core.utils import paginate, query_without_page

from . import services
from .forms import DonationForm, RequestForm
from .models import Donation


# ---------------------------------------------------------------- provider
@provider_required
def my_donations(request):
    services.expire_stale()
    qs = Donation.objects.filter(provider=request.provider).select_related("claimed_by").order_by("-created_at")
    status = request.GET.get("status", "")
    if status in Donation.Status.values:
        qs = qs.filter(status=status)
    return render(
        request,
        "donation/provider_list.html",
        {"page": paginate(request, qs, 15), "status": status, "statuses": Donation.Status.choices,
         "qs": query_without_page(request)},
    )


@provider_required
def donation_create(request):
    form = DonationForm(request.POST or None, provider=request.provider)
    if request.method == "POST" and form.is_valid():
        obj = form.save(commit=False)
        obj.provider = request.provider
        obj.save()
        messages.success(request, "Surplus listed. Approved NGOs can now request it.")
        return redirect("donation:my_donations")
    return render(
        request, "partials/form_page.html",
        {"form": form, "title": "List surplus food for donation", "cancel_url": "donation:my_donations"},
    )


@provider_required
def donation_update(request, pk):
    obj = get_object_or_404(Donation, pk=pk, provider=request.provider)
    if obj.status != Donation.Status.AVAILABLE:
        messages.error(request, "Only listings that nobody has requested yet can be edited.")
        return redirect("donation:detail", pk=pk)
    form = DonationForm(request.POST or None, instance=obj, provider=request.provider)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Listing updated.")
        return redirect("donation:detail", pk=pk)
    return render(
        request, "partials/form_page.html",
        {"form": form, "title": "Edit donation listing", "cancel_url": "donation:my_donations"},
    )


@provider_required
def donation_delete(request, pk):
    obj = get_object_or_404(Donation, pk=pk, provider=request.provider)
    if obj.status not in (Donation.Status.AVAILABLE, Donation.Status.EXPIRED):
        messages.error(request, "Only available or expired listings can be deleted.")
        return redirect("donation:detail", pk=pk)
    if request.method == "POST":
        obj.delete()
        messages.success(request, "Listing deleted.")
        return redirect("donation:my_donations")
    return render(request, "partials/confirm_delete.html", {"object": obj, "cancel_url": "donation:my_donations"})


@provider_required
@require_POST
def donation_respond(request, pk):
    action = request.POST.get("action")
    try:
        if action == "accept":
            services.respond(pk, request.provider, accept=True)
            messages.success(request, "Request accepted. The NGO can now collect the food.")
        elif action == "reject":
            services.respond(pk, request.provider, accept=False)
            messages.info(request, "Request rejected. The food is available again.")
        elif action == "collected":
            services.mark_collected(pk, request.provider)
            messages.success(request, "Marked as collected. Thank you for donating!")
        else:
            messages.error(request, "Unknown action.")
    except services.DonationError as exc:
        messages.error(request, str(exc))
    return redirect("donation:detail", pk=pk)


# --------------------------------------------------------------------- NGO
@approved_ngo_required
def browse(request):
    services.expire_stale()
    qs = services.visible_to_ngos().select_related("provider")
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(item_name__icontains=q)
    return render(
        request, "donation/browse.html",
        {"page": paginate(request, qs, 12), "q": q, "qs": query_without_page(request)},
    )


@approved_ngo_required
@require_POST
def request_donation(request, pk):
    form = RequestForm(request.POST)
    message = form.cleaned_data["message"] if form.is_valid() else ""
    try:
        services.claim_donation(pk, request.ngo, message)
        messages.success(request, "Request sent. The provider will accept or reject it.")
        return redirect("donation:detail", pk=pk)
    except services.DonationError as exc:
        messages.error(request, str(exc))
        return redirect("donation:browse")


@approved_ngo_required
def my_requests(request):
    services.expire_stale()
    qs = Donation.objects.filter(claimed_by=request.ngo).select_related("provider").order_by("-updated_at")
    return render(request, "donation/ngo_requests.html", {"page": paginate(request, qs, 15), "qs": query_without_page(request)})


@approved_ngo_required
@require_POST
def cancel_request(request, pk):
    try:
        services.cancel_request(pk, request.ngo)
        messages.info(request, "Request cancelled.")
    except services.DonationError as exc:
        messages.error(request, str(exc))
    return redirect("donation:my_requests")


# ------------------------------------------------------------ shared / admin
@admin_required
def all_donations(request):
    services.expire_stale()
    qs = Donation.objects.select_related("provider", "claimed_by").order_by("-created_at")
    status = request.GET.get("status", "")
    if status in Donation.Status.values:
        qs = qs.filter(status=status)
    return render(
        request, "donation/admin_list.html",
        {"page": paginate(request, qs, 20), "status": status, "statuses": Donation.Status.choices,
         "qs": query_without_page(request)},
    )


def _can_view(user, donation):
    if user.role == "ADMIN":
        return True
    if user.role == "PROVIDER":
        return donation.provider.user_id == user.pk
    if user.role == "NGO":
        ngo = getattr(user, "ngo_profile", None)
        if ngo is None or ngo.approval_status != "APPROVED":
            return False
        if donation.claimed_by_id == ngo.pk:
            return True
        return donation.status == Donation.Status.AVAILABLE and not donation.is_lapsed
    return False


def detail(request, pk):
    if not request.user.is_authenticated:
        from django.contrib.auth.views import redirect_to_login
        return redirect_to_login(request.get_full_path())
    services.expire_stale()
    donation = get_object_or_404(Donation.objects.select_related("provider", "claimed_by"), pk=pk)
    if not _can_view(request.user, donation):
        raise PermissionDenied
    return render(
        request, "donation/detail.html",
        {"donation": donation, "requests": donation.requests.select_related("ngo"), "form": RequestForm(),
         "now": timezone.now()},
    )
