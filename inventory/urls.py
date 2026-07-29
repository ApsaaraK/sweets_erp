# inventory/urls.py
from django.urls import path

app_name = "inventory"
urlpatterns = []

from django.urls import path
from . import barcode_views

app_name = "inventory"

urlpatterns = [
    path("scan/lookup/", barcode_views.scan_lookup, name="scan_lookup"),
    path("scan/receive/", barcode_views.scan_receive_stock, name="scan_receive_stock"),
]