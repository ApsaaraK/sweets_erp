"""
sweets_erp/urls.py
"""

from django.contrib import admin
from django.urls import include, path

admin.site.enable_nav_sidebar = False
admin.site.site_header = "Phoenix Administration"
admin.site.site_title = "Phoenix Admin"
admin.site.index_title = "Phoenix ERP Administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("accounts/", include("accounts.urls")),
    path("hr_payroll/", include("hr_payroll.urls")),
    path("inventory/", include("inventory.urls")),
    path("finance/", include("finance.urls")),
    path("delivery/", include("delivery.urls")),
    path("", include("dashboard.urls")),
    path("notifications/", include("notifications.urls")),
]