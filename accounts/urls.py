from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "accounts"

urlpatterns = [
    path("login/", views.AppLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
    path("register/provider/", views.register_provider, name="register_provider"),
    path("register/ngo/", views.register_ngo, name="register_ngo"),
    path("users/", views.user_list, name="user_list"),
    path("users/<int:pk>/toggle/", views.toggle_active, name="toggle_active"),
    path("ngos/", views.ngo_list, name="ngo_list"),
    path("ngos/<int:pk>/decision/", views.ngo_decision, name="ngo_decision"),
]
