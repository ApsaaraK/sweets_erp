"""
delivery/van_sale_views.py

Tablet order-entry flow: pick trip → add/select shop → add products → confirm.
Large tap targets, minimal typing.
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from inventory.models import Product, Warehouse
from .models import DeliveryTrip, VanCustomer, VanSaleOrder, VanSaleOrderItem, confirm_van_sale_with_notification


@login_required
def van_sale_new(request, trip_id):
    """Start a new order for the given trip — quick-add/select the shop first."""
    trip = get_object_or_404(DeliveryTrip, pk=trip_id)

    if request.method == "POST":
        customer, _ = VanCustomer.objects.get_or_create(
            name=request.POST.get("customer_name", "").strip(),
            defaults={"phone": request.POST.get("customer_phone", ""), "address": request.POST.get("customer_address", "")},
        )
        warehouse = Warehouse.objects.filter(is_active=True).first()
        order = VanSaleOrder.objects.create(trip=trip, customer=customer, warehouse=warehouse, created_by=request.user)
        return redirect("delivery:van_sale_items", order_id=order.id)

    return render(request, "delivery/van_sale_new.html", {"trip": trip})


@login_required
def van_sale_items(request, order_id):
    """Add product lines — barcode scan or manual search/tap-select."""
    order = get_object_or_404(VanSaleOrder, pk=order_id, status=VanSaleOrder.Status.DRAFT)
    products = Product.objects.all().order_by("category", "name")
    return render(request, "delivery/van_sale_items.html", {"order": order, "products": products, "items": order.items.select_related("product")})


@login_required
@require_POST
def van_sale_add_item(request, order_id):
    order = get_object_or_404(VanSaleOrder, pk=order_id, status=VanSaleOrder.Status.DRAFT)
    product_id = request.POST.get("product_id")
    quantity = request.POST.get("quantity", "1")
    product = get_object_or_404(Product, pk=product_id)

    try:
        quantity = int(quantity)
        if quantity <= 0:
            raise ValueError
    except ValueError:
        messages.error(request, "Enter a valid quantity.")
        return redirect("delivery:van_sale_items", order_id=order.id)

    existing = order.items.filter(product=product).first()
    if existing:
        existing.quantity += quantity
        existing.save(update_fields=["quantity"])
    else:
        VanSaleOrderItem.objects.create(order=order, product=product, quantity=quantity, unit_price=product.selling_price)

    return redirect("delivery:van_sale_items", order_id=order.id)


@login_required
@require_POST
def van_sale_remove_item(request, order_id, item_id):
    order = get_object_or_404(VanSaleOrder, pk=order_id, status=VanSaleOrder.Status.DRAFT)
    order.items.filter(pk=item_id).delete()
    return redirect("delivery:van_sale_items", order_id=order.id)


@login_required
@require_POST
def van_sale_confirm(request, order_id):
    order = get_object_or_404(VanSaleOrder, pk=order_id)
    try:
        confirm_van_sale_with_notification(order)
        messages.success(request, "Order confirmed.")
    except ValidationError as e:
        messages.error(request, str(e))
        return redirect("delivery:van_sale_items", order_id=order.id)
    return redirect("delivery:van_sale_confirmed", order_id=order.id)


@login_required
def van_sale_confirmed(request, order_id):
    order = get_object_or_404(VanSaleOrder, pk=order_id, status=VanSaleOrder.Status.CONFIRMED)
    return render(request, "delivery/van_sale_confirmed.html", {"order": order})