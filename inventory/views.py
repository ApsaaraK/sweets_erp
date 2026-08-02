from django.shortcuts import render

# Create your views here.
"""inventory/views.py additions — scan workflows for receiving, batch completion, dispatch."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import redirect, render

from .models import (
    DispatchOrder, ProductionBatch, PurchaseOrder, PurchaseOrderItem,
    RawMaterial, complete_production_batch, dispatch_stock,
)


@login_required
def scan_receive_po_item(request, po_id):
    po = PurchaseOrder.objects.filter(pk=po_id).first()
    if not po:
        messages.error(request, "Purchase order not found.")
        return redirect("inventory:scan_receive_po_item", po_id=po_id)

    if request.method == "POST":
        raw_material_id = request.POST.get("raw_material_id")
        quantity_received = request.POST.get("quantity_received")

        material = RawMaterial.objects.filter(pk=raw_material_id).first()
        if not material:
            messages.error(request, "Scan a raw material first.")
            return redirect("inventory:scan_receive_po_item", po_id=po_id)

        item, _ = PurchaseOrderItem.objects.get_or_create(
            purchase_order=po, raw_material=material,
            defaults={"quantity_ordered": quantity_received, "unit_price": material.unit_cost},
        )
        item.quantity_received = quantity_received
        item.save()
        messages.success(request, f"Received {quantity_received} of {material.name}.")
        return redirect("inventory:scan_receive_po_item", po_id=po_id)

    return render(request, "inventory/scan_receive_po.html", {"po": po})


@login_required
def scan_confirm_batch_product(request, batch_id):
    batch = ProductionBatch.objects.filter(pk=batch_id).first()
    if not batch:
        messages.error(request, "Production batch not found.")
        return redirect("inventory:scan_confirm_batch_product", batch_id=batch_id)

    if request.method == "POST":
        scanned_product_id = request.POST.get("product_id")
        if str(batch.product_id) != scanned_product_id:
            messages.error(request, "Scanned product does not match this batch's product — check before completing.")
            return redirect("inventory:scan_confirm_batch_product", batch_id=batch_id)

        try:
            complete_production_batch(batch)
            messages.success(request, f"Batch {batch.batch_number} completed.")
        except ValidationError as e:
            messages.error(request, str(e))
        return redirect("inventory:scan_confirm_batch_product", batch_id=batch_id)

    return render(request, "inventory/scan_confirm_batch.html", {"batch": batch})


@login_required
def scan_dispatch_pick(request, dispatch_order_id):
    order = DispatchOrder.objects.filter(pk=dispatch_order_id).first()
    if not order:
        messages.error(request, "Dispatch order not found.")
        return redirect("inventory:scan_dispatch_pick", dispatch_order_id=dispatch_order_id)

    if request.method == "POST":
        scanned_product_id = request.POST.get("product_id")
        if str(order.product_id) != scanned_product_id:
            messages.error(request, "Scanned item does not match this dispatch order's product.")
            return redirect("inventory:scan_dispatch_pick", dispatch_order_id=dispatch_order_id)

        try:
            dispatch_stock(order)
            messages.success(request, f"{order.order_number} dispatched.")
        except ValidationError as e:
            messages.error(request, str(e))
        return redirect("inventory:scan_dispatch_pick", dispatch_order_id=dispatch_order_id)

    return render(request, "inventory/scan_dispatch_pick.html", {"order": order})

