from django.urls import path
from . import api_views

app_name = "delivery"

urlpatterns = [
    path("api/log-location/", api_views.log_location, name="log_location"),
]