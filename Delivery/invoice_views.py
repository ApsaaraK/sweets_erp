"""delivery/invoice_views.py — PDF invoice generation via xhtml2pdf (pure Python, no system deps)."""

from django.contrib.auth.decorators import login_required
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.template.loader import get_template
from xhtml2pdf import pisa

from .models import VanSaleOrder


@login_required
def van_sale_invoice_pdf(request, order_id):
    order = get_object_or_404(VanSaleOrder, pk=order_id, status=VanSaleOrder.Status.CONFIRMED)
    template = get_template("delivery/invoice_pdf.html")
    html = template.render({"order": order, "items": order.items.select_related("product")})

    response = HttpResponse(content_type="application/pdf")
    disposition = "attachment" if request.GET.get("dl") else "inline"
    response["Content-Disposition"] = f'{disposition}; filename="invoice-{order.id}.pdf"'

    pisa_status = pisa.CreatePDF(html, dest=response)
    if pisa_status.err:
        return HttpResponse("PDF generation failed.", status=500)
    return response