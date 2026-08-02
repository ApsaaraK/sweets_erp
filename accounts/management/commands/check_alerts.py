# accounts/management/commands/check_alerts.py
"""
Daily scheduled checks — VEHICLE_SERVICE_DUE, EXPIRY_WARNING, PO_OVERDUE,
PAYMENT_OVERDUE. Each uses NotificationDedupe keyed by (category, object)
so re-running daily doesn't spam — only re-notifies if the dedupe row's
last_notified_at is more than 1 day old (i.e. once-per-day-while-active,
which is reasonable for time-sensitive overdue items, distinct from
LOW_STOCK's once-per-crossing approach since these are calendar-driven).
"""

from datetime import timedelta
from django.core.management.base import BaseCommand
from django.utils import timezone

from delivery.models import Vehicle
from finance.models import Income
from inventory.models import FinishedGoodsStock, PurchaseOrder
from notifications.models import NotificationDedupe
from notifications.services import create_notification


def should_notify(category, dedupe_key, min_interval_hours=20):
    dedupe, created = NotificationDedupe.objects.get_or_create(category=category, dedupe_key=dedupe_key, defaults={"is_active": True})
    if created:
        return True
    if timezone.now() - dedupe.last_notified_at > timedelta(hours=min_interval_hours):
        dedupe.save()  # touches last_notified_at via auto_now
        return True
    return False


class Command(BaseCommand):
    help = "Runs all time-based notification checks."

    def handle(self, *args, **options):
        today = timezone.now().date()

        # 1. VEHICLE_SERVICE_DUE
        for vehicle in Vehicle.objects.filter(status=Vehicle.Status.ACTIVE, next_service_due__isnull=False):
            if vehicle.next_service_due <= today + timedelta(days=7):
                key = f"vehicle:{vehicle.id}:service"
                if should_notify("VEHICLE_SERVICE_DUE", key):
                    create_notification(
                        category="VEHICLE_SERVICE_DUE", title=f"Service due: {vehicle.registration_number}",
                        message=f"Next service due {vehicle.next_service_due}.",
                        source_object=vehicle, severity="WARNING",
                    )

        # 2. EXPIRY_WARNING
        for stock in FinishedGoodsStock.objects.filter(current_quantity__gt=0, expiry_date__lte=today + timedelta(days=3)):
            key = f"fgstock:{stock.id}"
            if should_notify("EXPIRY_WARNING", key):
                create_notification(
                    category="EXPIRY_WARNING", title=f"Expiring soon: {stock.product.name}",
                    message=f"Batch {stock.batch_number} expires {stock.expiry_date} ({stock.current_quantity} units).",
                    source_object=stock, severity="WARNING",
                )

        # 3. PO_OVERDUE
        for po in PurchaseOrder.objects.filter(status=PurchaseOrder.Status.PENDING, expected_delivery_date__lt=today):
            key = f"po:{po.id}"
            if should_notify("PO_OVERDUE", key):
                create_notification(
                    category="PO_OVERDUE", title=f"PO#{po.id} overdue",
                    message=f"Expected {po.expected_delivery_date}, still Pending — supplier {po.supplier.name}.",
                    source_object=po, severity="WARNING",
                )

        # 4. PAYMENT_OVERDUE (assumes 30-day terms from sale date — adjust if you have a due_date field)
        overdue_cutoff = today - timedelta(days=30)
        for income in Income.objects.filter(payment_status__in=["PENDING", "PARTIAL"], date__lt=overdue_cutoff):
            key = f"income:{income.id}"
            if should_notify("PAYMENT_OVERDUE", key):
                create_notification(
                    category="PAYMENT_OVERDUE", title=f"Payment overdue: {income.customer_name}",
                    message=f"Rs. {income.total_amount} from {income.date}, still {income.get_payment_status_display()}.",
                    source_object=income, severity="CRITICAL",
                )

        self.stdout.write(self.style.SUCCESS("check_alerts completed."))