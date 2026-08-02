"""
notifications/models.py

Category is a TextChoices enum for validation/admin convenience, but
adding a new one later is just a one-line addition + migration — no
model restructuring. create_notification() works with any string
category; ROLE_CATEGORY_DEFAULTS (defaults.py) is where you'd add the
new category's default role mapping.
"""

from django.conf import settings
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.db import models


class NotificationCategory(models.TextChoices):
    LOW_STOCK = "LOW_STOCK", "Low Stock"
    EXPIRY_WARNING = "EXPIRY_WARNING", "Expiry Warning"
    VEHICLE_BREAKDOWN = "VEHICLE_BREAKDOWN", "Vehicle Breakdown"
    VEHICLE_SERVICE_DUE = "VEHICLE_SERVICE_DUE", "Vehicle Service Due"
    PO_OVERDUE = "PO_OVERDUE", "Purchase Order Overdue"
    LEAVE_PENDING = "LEAVE_PENDING", "Leave Request Pending"
    PAYROLL_DUE = "PAYROLL_DUE", "Payroll Due"
    PAYMENT_OVERDUE = "PAYMENT_OVERDUE", "Payment Overdue"
    ORDER_PLACED = "ORDER_PLACED", "Order Placed"


class Severity(models.TextChoices):
    INFO = "INFO", "Info"
    WARNING = "WARNING", "Warning"
    CRITICAL = "CRITICAL", "Critical"


class Notification(models.Model):
    """One notification for one recipient. Never deleted — mark-as-read only."""

    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notifications")
    title = models.CharField(max_length=200)
    message = models.CharField(max_length=500)
    category = models.CharField(max_length=30, choices=NotificationCategory.choices)
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.INFO)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE, null=True, blank=True)
    object_id = models.PositiveIntegerField(null=True, blank=True)
    source_object = GenericForeignKey("content_type", "object_id")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=["recipient", "is_read"], name="notif_recipient_read_idx"),
            models.Index(fields=["category"], name="notif_category_idx"),
        ]

    def __str__(self):
        return f"{self.recipient.username}: {self.title}"


class NotificationPreference(models.Model):
    """Per-user, per-category on/off toggle. Absence of a row = default enabled."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="notification_preferences")
    category = models.CharField(max_length=30, choices=NotificationCategory.choices)
    is_enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["user", "category"], name="unique_pref_per_user_category"),
        ]

    def __str__(self):
        return f"{self.user.username} — {self.category}: {'on' if self.is_enabled else 'off'}"


class NotificationDedupe(models.Model):
    """
    Tracks whether a specific (category, dedupe_key) issue is currently
    "active" so triggers don't re-notify every movement/every day for
    the same ongoing problem. See services.py and check_alerts.py for
    how each trigger type uses this.
    """

    category = models.CharField(max_length=30)
    dedupe_key = models.CharField(max_length=200, help_text="e.g. 'rawmaterial:14' or 'vehicle:3:service'")
    last_notified_at = models.DateTimeField(auto_now=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["category", "dedupe_key"], name="unique_dedupe_per_category_key"),
        ]

    def __str__(self):
        return f"{self.category}:{self.dedupe_key} ({'active' if self.is_active else 'cleared'})"