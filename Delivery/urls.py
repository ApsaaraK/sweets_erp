from django.urls import path
from . import api_views, views
from . import van_sale_views, invoice_views

app_name = "delivery"

urlpatterns = [
    path("my-trips/", views.my_trips, name="my_trips"),
    path("api/log-location/", api_views.log_location, name="log_location"),
    path("van-sale/new/<int:trip_id>/", van_sale_views.van_sale_new, name="van_sale_new"),
    path("van-sale/<int:order_id>/items/", van_sale_views.van_sale_items, name="van_sale_items"),
    path("van-sale/<int:order_id>/add-item/", van_sale_views.van_sale_add_item, name="van_sale_add_item"),
    path("van-sale/<int:order_id>/remove-item/<int:item_id>/", van_sale_views.van_sale_remove_item, name="van_sale_remove_item"),
    path("van-sale/<int:order_id>/confirm/", van_sale_views.van_sale_confirm, name="van_sale_confirm"),
    path("van-sale/<int:order_id>/confirmed/", van_sale_views.van_sale_confirmed, name="van_sale_confirmed"),
    path("van-sale/<int:order_id>/invoice.pdf", invoice_views.van_sale_invoice_pdf, name="van_sale_invoice_pdf"),
]