"""
finance/integrations.py

Signal handlers connecting hr_payroll and inventory events into Expense.
Import this module's signals in finance/apps.py's ready() method so
Django actually registers them (see note below).
"""

from django.db.models.signals import post_save
from django.dispatch import receiver

from hr_payroll.models import PayrollBatch
from inventory.models import PurchaseOrder

from .models import ChartOfAccounts, Expense


@receiver(post_save, sender=PayrollBatch)
def create_expense_from_finalized_payroll(sender, instance, **kwargs):
    """
    When a PayrollBatch's status becomes FINALIZED, create (or update, if
    re-finalized) a matching Expense for the total company cost. Draft
    batches don't generate an expense — only finalized ones represent
    money that's actually committed to go out.
    """
    if instance.status != PayrollBatch.Status.FINALIZED:
        return

    salaries_account, _ = ChartOfAccounts.objects.get_or_create(
        account_name="Salaries", defaults={"account_type": ChartOfAccounts.AccountType.EXPENSE}
    )

    Expense.objects.update_or_create(
        payroll_batch=instance,
        defaults=dict(
            account=salaries_account,
            category=Expense.Category.SALARIES,
            amount=instance.total_company_cost,
            date=instance.generated_date.date(),
            description=f"Payroll for {instance.month:02d}/{instance.year}",
            paid_to="Employees (payroll batch)",
            payment_method=Expense.PaymentMethod.BANK_TRANSFER,
        ),
    )

"""finance/integrations.py (continued)"""

@receiver(post_save, sender=PurchaseOrder)
def create_expense_from_received_po(sender, instance, **kwargs):
    """
    When a PurchaseOrder's status becomes RECEIVED, create (or update) a
    matching Expense for its total value. Uses PurchaseOrder.total_value,
    which sums quantity_ordered × unit_price across all line items —
    NOT quantity_received, so a partially-received PO still books the
    full committed cost once marked Received. Flag if you want this to
    track partial receipt instead (see assumptions below).
    """
    if instance.status != PurchaseOrder.Status.RECEIVED:
        return

    raw_material_account, _ = ChartOfAccounts.objects.get_or_create(
        account_name="Raw Material Purchases", defaults={"account_type": ChartOfAccounts.AccountType.EXPENSE}
    )

    Expense.objects.update_or_create(
        purchase_order=instance,
        defaults=dict(
            account=raw_material_account,
            category=Expense.Category.RAW_MATERIAL,
            amount=instance.total_value,
            date=instance.order_date,
            description=f"PO#{instance.pk} — {instance.supplier.name}",
            paid_to=instance.supplier.name,
            payment_method=Expense.PaymentMethod.BANK_TRANSFER,
        ),
    )