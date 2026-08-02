"""
inventory/label_views.py

Printable barcode label pages — plain HTML styled for direct browser
printing (Ctrl+P), no PDF library. Default label size: 50mm x 25mm.
"""

import base64

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render

from .barcode_utils import generate_barcode_image
from .models import FinishedGoodsStock, Product, RawMaterial


@login_required
def raw_material_label(request, pk):
    material = RawMaterial.objects.filter(pk=pk).first()
    if not material:
        raise Http404

    image_buffer = generate_barcode_image(material.barcode)
    image_b64 = base64.b64encode(image_buffer.read()).decode("ascii")

    context = {
        "item_name": material.name,
        "unit": material.get_unit_of_measure_display(),
        "barcode_value": material.barcode,
        "barcode_image_b64": image_b64,
        "batch_info": None,
    }
    return render(request, "inventory/label.html", context)


@login_required
def product_label(request, pk, batch_number=None):
    product = Product.objects.filter(pk=pk).first()
    if not product:
        raise Http404

    image_buffer = generate_barcode_image(product.barcode)
    image_b64 = base64.b64encode(image_buffer.read()).decode("ascii")

    batch_info = None
    if batch_number:
        stock = FinishedGoodsStock.objects.filter(product=product, batch_number=batch_number).first()
        if stock:
            batch_info = {"batch_number": stock.batch_number, "expiry_date": stock.expiry_date}

    context = {
        "item_name": product.name,
        "unit": product.packing_size,
        "barcode_value": product.barcode,
        "barcode_image_b64": image_b64,
        "batch_info": batch_info,
    }
    return render(request, "inventory/label.html", context)