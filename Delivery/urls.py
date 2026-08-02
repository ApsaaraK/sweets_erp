from django.urls import path
from . import api_views, views

app_name = "delivery"

urlpatterns = [
    path("my-trips/", views.my_trips, name="my_trips"),
    path("api/log-location/", api_views.log_location, name="log_location"),
]