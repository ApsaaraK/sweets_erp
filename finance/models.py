"""
finance/models.py

Simple categorized ledger (not double-entry). Expense and Income both tag
against ChartOfAccounts for reporting, but there's no debit/credit pairing
enforced.
"""

from django.db import models
from django.core.exceptions import ValidationError

from hr_payroll.models import PayrollBatch
from inventory.models import DispatchOrder, Product, PurchaseOrder


class ChartOfAccounts(models.Model):
    """Simple account categorization — not a double-entry ledger."""

    class AccountType(models.TextChoices):
        ASSET = "ASSET", "Asset"
        LIABILITY = "LIABILITY", "Liability"
        INCOME = "INCOME", "Income"
        EXPENSE = "EXPENSE", "Expense"
        EQUITY = "EQUITY", "Equity"

    account_name = models.CharField(max_length=100, unique=True)
    account_type = models.CharField(max_length=20, choices=AccountType.choices)

    class Meta:
        ordering = ["account_type", "account_name"]
        verbose_name_plural = "Chart of accounts"

    def __str__(self):
        return f"{self.account_name} ({self.get_account_type_display()})"


class Expense(models.Model):
    """
    A recorded outgoing cost. Payroll and raw material purchase expenses
    are created automatically via integrations.py — but can also be
    entered manually for Utilities/Rent/Transport/Other.
    """

    class Category(models.TextChoices):
        RAW_MATERIAL = "RAW_MATERIAL", "Raw Material Purchase"
        SALARIES = "SALARIES", "Salaries"
        UTILITIES = "UTILITIES", "Utilities"
        RENT = "RENT", "Rent"
        TRANSPORT = "TRANSPORT", "Transport"
        OTHER = "OTHER", "Other"

    class PaymentMethod(models.TextChoices):
        CASH = "CASH", "Cash"
        BANK_TRANSFER = "BANK_TRANSFER", "Bank Transfer"
        CHEQUE = "CHEQUE", "Cheque"
        CARD = "CARD", "Card"

    account = models.ForeignKey(ChartOfAccounts, on_delete=models.PROTECT, related_name="expenses", limit_choices_to={"account_type": "EXPENSE"})
    category = models.CharField(max_length=20, choices=Category.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    date = models.DateField()
    description = models.CharField(max_length=255, blank=True)
    paid_to = models.CharField(max_length=150, blank=True)
    payment_method = models.CharField(max_length=20, choices=PaymentMethod.choices, default=PaymentMethod.BANK_TRANSFER)

    payroll_batch = models.ForeignKey(
        PayrollBatch, on_delete=models.PROTECT, null=True, blank=True, related_name="expenses",
        help_text="Set automatically when this expense was generated from a finalized payroll run.",
    )
    purchase_order = models.ForeignKey(
        PurchaseOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="expenses",
        help_text="Set automatically when this expense was generated from a received purchase order.",
    )

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.CheckConstraint(condition=models.Q(amount__gte=0), name="expense_amount_non_negative"),
        ]

    def __str__(self):
        return f"{self.get_category_display()} — Rs. {self.amount} ({self.date})"

    def clean(self):
        if self.payroll_batch and self.purchase_order:
            raise ValidationError("An expense should link to at most one of payroll_batch or purchase_order, not both.")


class Income(models.Model):
    """
    A sale. Reduces FinishedGoodsStock via a linked DispatchOrder.
    """

    class PaymentStatus(models.TextChoices):
        PAID = "PAID", "Paid"
        PENDING = "PENDING", "Pending"
        PARTIAL = "PARTIAL", "Partial"

    account = models.ForeignKey(ChartOfAccounts, on_delete=models.PROTECT, related_name="incomes", limit_choices_to={"account_type": "INCOME"})
    customer_name = models.CharField(max_length=150)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="sales")
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    total_amount = models.DecimalField(max_digits=12, decimal_places=2, editable=False)
    date = models.DateField()
    payment_status = models.CharField(max_length=20, choices=PaymentStatus.choices, default=PaymentStatus.PENDING)
    dispatch_order = models.ForeignKey(
        DispatchOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="income_records",
        help_text="Links this sale to the inventory dispatch that reduced finished goods stock.",
    )

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="income_unit_price_non_negative"),
            models.CheckConstraint(condition=models.Q(total_amount__gte=0), name="income_total_non_negative"),
        ]
        indexes = [
            models.Index(fields=["payment_status"], name="income_payment_status_idx"),
        ]

    def __str__(self):
        return f"{self.customer_name} — {self.product.name} x {self.quantity} ({self.date})"

    def save(self, *args, **kwargs):
        self.total_amount = self.quantity * self.unit_price
        super().save(*args, **kwargs)

# finance/models.py — Expense.Category, add two lines:
class Category(models.TextChoices):
    RAW_MATERIAL = "RAW_MATERIAL", "Raw Material Purchase"
    SALARIES = "SALARIES", "Salaries"
    UTILITIES = "UTILITIES", "Utilities"
    RENT = "RENT", "Rent"
    VEHICLE_FUEL = "VEHICLE_FUEL", "Vehicle Fuel"
    VEHICLE_MAINTENANCE = "VEHICLE_MAINTENANCE", "Vehicle Maintenance"
    TRANSPORT = "TRANSPORT", "Transport"
    OTHER = "OTHER", "Other"
# finance/models.py — Expense model, add these two fields alongside payroll_batch/purchase_order:
fuel_log = models.ForeignKey(
    "delivery.FuelLog", on_delete=models.PROTECT, null=True, blank=True, related_name="expenses",
)
maintenance_log = models.ForeignKey(
    "delivery.MaintenanceLog", on_delete=models.PROTECT, null=True, blank=True, related_name="expenses",
)

def clean(self):
    linked_sources = [self.payroll_batch, self.purchase_order, self.fuel_log, self.maintenance_log]
    if sum(1 for s in linked_sources if s) > 1:
        raise ValidationError("An expense should link to at most one auto-source.")