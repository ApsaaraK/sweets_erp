"""inventory/urls.py"""

from django.urls import path

from . import barcode_views, label_views, views

app_name = "inventory"

urlpatterns = [
    path("scan/lookup/", barcode_views.scan_lookup, name="scan_lookup"),
    path("scan/receive/", barcode_views.scan_receive_stock, name="scan_receive_stock"),
    path("scan/lookup-json/", barcode_views.scan_lookup_json, name="scan_lookup_json"),
    path("label/raw-material/<int:pk>/", label_views.raw_material_label, name="raw_material_label"),
    path("label/product/<int:pk>/", label_views.product_label, name="product_label"),
    path("label/product/<int:pk>/<str:batch_number>/", label_views.product_label, name="product_label_batch"),
    path("scan/receive/<int:po_id>/", views.scan_receive_po_item, name="scan_receive_po_item"),
    path("scan/confirm-batch/<int:batch_id>/", views.scan_confirm_batch_product, name="scan_confirm_batch_product"),
    path("scan/dispatch/<int:dispatch_order_id>/", views.scan_dispatch_pick, name="scan_dispatch_pick"),
]