"""Role-based access decorators. Every view in the project is wrapped by one of these."""
from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect


def role_required(*roles):
    """Allow only authenticated users whose role is in `roles`; anyone else gets 403."""

    def decorator(view):
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            if request.user.role not in roles or not request.user.is_active:
                raise PermissionDenied
            return view(request, *args, **kwargs)

        return login_required(wrapper)

    return decorator


def provider_required(view):
    """Food provider with a profile. Sets request.provider (ProviderProfile)."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.user.role != "PROVIDER":
            raise PermissionDenied
        profile = getattr(request.user, "provider_profile", None)
        if profile is None:
            raise PermissionDenied("This account has no provider profile.")
        request.provider = profile
        return view(request, *args, **kwargs)

    return login_required(wrapper)


def approved_ngo_required(view):
    """NGO whose registration has been approved by an admin. Sets request.ngo (NGOProfile)."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if request.user.role != "NGO":
            raise PermissionDenied
        profile = getattr(request.user, "ngo_profile", None)
        if profile is None:
            raise PermissionDenied("This account has no NGO profile.")
        if profile.approval_status != "APPROVED":
            messages.warning(request, "Your NGO account is not approved yet.")
            return redirect("dashboard:home")
        request.ngo = profile
        return view(request, *args, **kwargs)

    return login_required(wrapper)


admin_required = role_required("ADMIN")
