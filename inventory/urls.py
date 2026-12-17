from django.urls import path

from . import views

app_name = "inventory"

urlpatterns = [
    path("", views.ingredient_list, name="ingredient_list"),
    path("new/", views.ingredient_create, name="ingredient_create"),
    path("<int:pk>/edit/", views.ingredient_update, name="ingredient_update"),
    path("<int:pk>/delete/", views.ingredient_delete, name="ingredient_delete"),
    path("alerts/", views.expiry_alerts, name="expiry_alerts"),
    path("menu/", views.fooditem_list, name="fooditem_list"),
    path("menu/new/", views.fooditem_create, name="fooditem_create"),
    path("menu/<int:pk>/edit/", views.fooditem_update, name="fooditem_update"),
    path("menu/<int:pk>/delete/", views.fooditem_delete, name="fooditem_delete"),
]
