from django.contrib import admin
from django.urls import include, path

from core.views import health

urlpatterns = [
    path("admin/", admin.site.urls),
    path("health/", health, name="health"),
    path("accounts/", include("accounts.urls")),
    path("inventory/", include("inventory.urls")),
    path("prediction/", include("prediction.urls")),
    path("waste/", include("waste.urls")),
    path("donations/", include("donation.urls")),
    path("", include("dashboard.urls")),
]
