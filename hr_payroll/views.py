# hr_payroll/views.py

"""
Minimal template view for a monthly payroll cost report. Matches the
"internal UI, templates + Bootstrap" default from the project spec.
"""

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from .models import PayrollBatch


@login_required
def payroll_report(request):
    """
    Lists all payroll batches with their total company cost, most recent
    first. Intended for Finance/Admin roles — role-gating to be added
    once permission classes are wired up across the project.
    """
    batches = PayrollBatch.objects.select_related("run_by").prefetch_related("payslips")
    return render(request, "hr_payroll/payroll_report.html", {"batches": batches})