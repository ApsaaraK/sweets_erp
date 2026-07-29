"""
inventory/barcode_views.py

Barcode-scan-driven views. A USB scanner types the code + Enter into a
focused text input — these views just need a text field to receive that
input and a lookup/action to run once submitted.
"""

from decimal import Decimal, InvalidOperation

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.contrib import messages

from .models import Product, RawMaterial, StockMovement


@login_required
def scan_lookup(request):
    """
    General-purpose scan page: type/scan a barcode, see whether it
    matches a RawMaterial or a Product, and its current stock level.
    Doesn't change anything — just a fast "what is this and how much
    do we have" check, e.g. for someone doing a manual stock count.
    """
    result = None
    barcode = request.GET.get("barcode", "").strip()

    if barcode:
        material = RawMaterial.objects.filter(barcode=barcode).first()
        product = Product.objects.filter(barcode=barcode).first()

        if material:
            result = {"type": "raw_material", "object": material}
        elif product:
            result = {"type": "product", "object": product}
        else:
            messages.warning(request, f"No item found for barcode: {barcode}")

    return render(request, "inventory/scan_lookup.html", {"result": result, "last_barcode": barcode})


@login_required
def scan_receive_stock(request):
    """
    Scan-to-receive workflow: scan a raw material's barcode, enter a
    quantity, submit — creates a PURCHASE_IN StockMovement directly.
    Intended for quick warehouse receiving without opening a full
    PurchaseOrder form each time (e.g. topping up loose/bulk items).
    """
    if request.method == "POST":
        barcode = request.POST.get("barcode", "").strip()
        quantity_raw = request.POST.get("quantity", "").strip()

        material = RawMaterial.objects.filter(barcode=barcode).first()
        if not material:
            messages.error(request, f"No raw material found for barcode: {barcode}")
            return redirect("inventory:scan_receive_stock")

        try:
            quantity = Decimal(quantity_raw)
            if quantity <= 0:
                raise InvalidOperation
        except InvalidOperation:
            messages.error(request, "Enter a valid positive quantity.")
            return redirect("inventory:scan_receive_stock")

        StockMovement.objects.create(
            raw_material=material,
            movement_type=StockMovement.MovementType.PURCHASE_IN,
            quantity=quantity,
            reference="Scan-in (manual receiving)",
            recorded_by=request.user,
        )
        messages.success(request, f"Received {quantity} {material.get_unit_of_measure_display()} of {material.name}. New stock: {material.current_stock_quantity}")
        return redirect("inventory:scan_receive_stock")

    return render(request, "inventory/scan_receive.html")