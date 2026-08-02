"""
inventory/barcode_views.py

Barcode-scan-driven views. A USB scanner types the code + Enter into a
focused text input — these views just need a text field to receive that
input and a lookup/action to run once submitted.
"""

import json
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect, render
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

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


@login_required
@require_POST
@csrf_protect
def scan_lookup_json(request):
    """
    JSON lookup endpoint for the reusable scan-input JS pattern
    (static/js/scan-input.js). Used by the three scan-wired workflow
    pages: PO receiving, batch confirmation, dispatch picking.
    Distinct from scan_lookup() above, which renders an HTML page for
    manual browsing rather than returning JSON for JS to consume.
    """
    try:
        payload = json.loads(request.body)
    except json.JSONDecodeError:
        return JsonResponse({"error": "Invalid request body."}, status=400)

    code = (payload.get("barcode") or "").strip()
    if not code:
        return JsonResponse({"error": "No barcode provided."}, status=400)

    material = RawMaterial.objects.filter(barcode=code).first()
    if material:
        return JsonResponse({
            "type": "raw_material", "id": material.id, "name": material.name,
            "unit": material.get_unit_of_measure_display(),
            "current_stock": str(material.current_stock_quantity),
            "reorder_level": str(material.reorder_level),
        })

    product = Product.objects.filter(barcode=code).first()
    if product:
        return JsonResponse({
            "type": "product", "id": product.id, "name": product.name,
            "sku": product.sku, "unit": product.get_unit_of_measure_display(),
        })

    return JsonResponse({"error": f"No item found for barcode: {code}"}, status=404)