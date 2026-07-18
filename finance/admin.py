"""finance/admin.py"""

from django.contrib import admin

from .models import ChartOfAccounts, Expense, Income


@admin.register(ChartOfAccounts)
class ChartOfAccountsAdmin(admin.ModelAdmin):
    list_display = ("account_name", "account_type")
    list_filter = ("account_type",)
    search_fields = ("account_name",)


@admin.register(Expense)
class ExpenseAdmin(admin.ModelAdmin):
    list_display = ("category", "amount", "date", "paid_to", "payment_method", "payroll_batch", "purchase_order")
    list_filter = ("category", "payment_method", "date")
    search_fields = ("paid_to", "description")
    autocomplete_fields = ("account", "payroll_batch", "purchase_order")
    readonly_fields = ("payroll_batch", "purchase_order")


@admin.register(Income)
class IncomeAdmin(admin.ModelAdmin):
    list_display = ("customer_name", "product", "quantity", "unit_price", "total_amount", "date", "payment_status")
    list_filter = ("payment_status", "product", "date")
    search_fields = ("customer_name",)
    autocomplete_fields = ("account", "product", "dispatch_order")
    readonly_fields = ("total_amount",)