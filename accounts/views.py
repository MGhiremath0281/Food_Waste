from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.views import LoginView
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from core.permissions import admin_required
from core.utils import paginate, query_without_page

from .forms import LoginForm, NGORegistrationForm, ProviderRegistrationForm
from .models import NGOProfile, User


class AppLoginView(LoginView):
    template_name = "accounts/login.html"
    authentication_form = LoginForm
    redirect_authenticated_user = True


def register_provider(request):
    if request.user.is_authenticated:
        return redirect("dashboard:home")
    form = ProviderRegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Welcome! Your provider account is ready.")
        return redirect("dashboard:home")
    return render(
        request,
        "accounts/register.html",
        {"form": form, "heading": "Register as a Food Provider", "submit": "Create provider account"},
    )


def register_ngo(request):
    if request.user.is_authenticated:
        return redirect("dashboard:home")
    form = NGORegistrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(
            request, "NGO registered. An administrator must approve it before you can request food."
        )
        return redirect("accounts:login")
    return render(
        request,
        "accounts/register.html",
        {"form": form, "heading": "Register an NGO", "submit": "Submit for approval"},
    )


@admin_required
def user_list(request):
    qs = User.objects.all().order_by("role", "username")
    q = request.GET.get("q", "").strip()
    role = request.GET.get("role", "")
    if q:
        qs = qs.filter(Q(username__icontains=q) | Q(email__icontains=q))
    if role in User.Role.values:
        qs = qs.filter(role=role)
    return render(
        request,
        "accounts/user_list.html",
        {
            "page": paginate(request, qs, 20),
            "q": q,
            "role": role,
            "roles": User.Role.choices,
            "qs": query_without_page(request),
        },
    )


@admin_required
@require_POST
def toggle_active(request, pk):
    user = get_object_or_404(User, pk=pk)
    if user.pk == request.user.pk:
        messages.error(request, "You cannot deactivate your own account.")
    else:
        user.is_active = not user.is_active
        user.save(update_fields=["is_active"])
        state = "activated" if user.is_active else "deactivated"
        messages.success(request, f"{user.username} {state}.")
    return redirect("accounts:user_list")


@admin_required
def ngo_list(request):
    status = request.GET.get("status", "")
    qs = NGOProfile.objects.select_related("user").order_by("approval_status", "-created_at")
    if status in NGOProfile.Approval.values:
        qs = qs.filter(approval_status=status)
    return render(
        request,
        "accounts/ngo_list.html",
        {"ngos": qs, "status": status, "statuses": NGOProfile.Approval.choices},
    )


@admin_required
@require_POST
def ngo_decision(request, pk):
    ngo = get_object_or_404(NGOProfile, pk=pk)
    action = request.POST.get("action")
    if action == "approve":
        ngo.approval_status = NGOProfile.Approval.APPROVED
        ngo.approved_by = request.user
        ngo.approved_at = timezone.now()
        messages.success(request, f"{ngo.org_name} approved.")
    elif action == "reject":
        ngo.approval_status = NGOProfile.Approval.REJECTED
        ngo.approved_by = request.user
        ngo.approved_at = timezone.now()
        messages.warning(request, f"{ngo.org_name} rejected.")
    else:
        messages.error(request, "Unknown action.")
        return redirect("accounts:ngo_list")
    ngo.save()
    return redirect(request.POST.get("next") or "accounts:ngo_list")
