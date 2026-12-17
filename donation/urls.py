from django.urls import path

from . import views

app_name = "donation"

urlpatterns = [
    path("", views.my_donations, name="my_donations"),
    path("new/", views.donation_create, name="create"),
    path("<int:pk>/", views.detail, name="detail"),
    path("<int:pk>/edit/", views.donation_update, name="update"),
    path("<int:pk>/delete/", views.donation_delete, name="delete"),
    path("<int:pk>/respond/", views.donation_respond, name="respond"),
    path("browse/", views.browse, name="browse"),
    path("<int:pk>/request/", views.request_donation, name="request"),
    path("requests/", views.my_requests, name="my_requests"),
    path("<int:pk>/cancel/", views.cancel_request, name="cancel_request"),
    path("all/", views.all_donations, name="all"),
]
