"""
notifications/defaults.py

Which roles get which categories by default. Read live by
create_notification() — no seeded rows needed, so a new user with
role=Inventory gets LOW_STOCK immediately, zero setup. To add a new
category: add it to NotificationCategory in models.py (migration),
then add it to the role lists here that should see it by default.
"""

from accounts.models import User

ROLE_CATEGORY_DEFAULTS = {
    User.Role.ADMIN: [
        "LOW_STOCK", "EXPIRY_WARNING", "VEHICLE_BREAKDOWN", "VEHICLE_SERVICE_DUE",
        "PO_OVERDUE", "LEAVE_PENDING", "PAYROLL_DUE", "PAYMENT_OVERDUE",
    ],
    User.Role.HR: ["LEAVE_PENDING", "PAYROLL_DUE"],
    User.Role.INVENTORY: ["LOW_STOCK", "EXPIRY_WARNING", "PO_OVERDUE"],
    User.Role.DELIVERY: ["VEHICLE_BREAKDOWN", "VEHICLE_SERVICE_DUE"],
    User.Role.FINANCE: ["PAYMENT_OVERDUE", "PO_OVERDUE", "PAYROLL_DUE"],
    User.Role.SUPERVISOR: ["LOW_STOCK", "VEHICLE_BREAKDOWN", "ORDER_PLACED"],
}