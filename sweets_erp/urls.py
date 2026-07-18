"""
sweets_erp/urls.py
"""

from django.contrib import admin
from django.urls import include, path

admin.site.enable_nav_sidebar = False

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("hr_payroll/", include("hr_payroll.urls")),
    path("inventory/", include("inventory.urls")),
    path("finance/", include("finance.urls")),
    path("", include("dashboard.urls")),
]