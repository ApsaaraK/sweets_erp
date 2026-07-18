# hr_payroll/urls.py

from django.urls import path

from . import views

app_name = "hr_payroll"

urlpatterns = [
    path("payroll/report/", views.payroll_report, name="payroll_report"),
]