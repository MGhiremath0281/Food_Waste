from django.shortcuts import render

from . import services


def home(request):
    user = request.user
    if not user.is_authenticated:
        return render(request, "landing.html")
    item_id = request.GET.get("item")
    item_id = int(item_id) if item_id and item_id.isdigit() else None
    if user.role == "ADMIN":
        return render(request, "dashboard/admin.html", {"d": services.admin_data(item_id), "item_id": item_id})
    if user.role == "PROVIDER":
        profile = getattr(user, "provider_profile", None)
        if profile is None:
            return render(request, "dashboard/no_profile.html")
        return render(request, "dashboard/provider.html", {"d": services.provider_data(profile, item_id), "item_id": item_id})
    profile = getattr(user, "ngo_profile", None)
    if profile is None:
        return render(request, "dashboard/no_profile.html")
    return render(request, "dashboard/ngo.html", {"d": services.ngo_data(profile)})
