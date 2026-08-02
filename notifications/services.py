"""
notifications/services.py

create_notification() is the single entry point every trigger calls —
so recipient-lookup logic lives here once, not duplicated per trigger.
"""

from accounts.models import User
from .defaults import ROLE_CATEGORY_DEFAULTS
from .models import Notification, NotificationPreference


def create_notification(category, title, message, source_object=None, severity="INFO"):
    default_role_users = User.objects.filter(
        role__in=[role for role, cats in ROLE_CATEGORY_DEFAULTS.items() if category in cats]
    )

    disabled_user_ids = set(
        NotificationPreference.objects.filter(category=category, is_enabled=False).values_list("user_id", flat=True)
    )
    opted_in_user_ids = set(
        NotificationPreference.objects.filter(category=category, is_enabled=True)
        .exclude(user__in=default_role_users)
        .values_list("user_id", flat=True)
    )

    recipient_ids = {u.id for u in default_role_users if u.id not in disabled_user_ids} | opted_in_user_ids

    notifications = []
    for user_id in recipient_ids:
        notif = Notification(recipient_id=user_id, title=title, message=message, category=category, severity=severity)
        if source_object is not None:
            notif.source_object = source_object
        notifications.append(notif)

    Notification.objects.bulk_create(notifications)
    return len(notifications)