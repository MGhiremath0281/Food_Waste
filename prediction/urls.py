from django.urls import path

from . import views

app_name = "prediction"

urlpatterns = [
    path("", views.predict, name="predict"),
    path("plan/", views.plan, name="plan"),
    path("history/", views.history, name="history"),
    path("model/", views.model_info, name="model_info"),
    path("model/retrain/", views.retrain, name="retrain"),
    path("settings/", views.settings_view, name="settings"),
]
