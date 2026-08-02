"""
accounts/models.py

Custom User model for sweets_erp. Every other app's audit fields
(created_by, approved_by, etc.) will FK into this model, so it must
exist and be migrated first.
"""

from django.contrib.auth.models import AbstractUser
from django.contrib.auth.models import Group
from django.db import models


class User(AbstractUser):
    """
    Custom user model extending Django's AbstractUser with a `role` field
    used for role-based permission checks throughout the ERP.
    """

    class Role(models.TextChoices):
        ADMIN = "ADMIN", "Admin"
        HR = "HR", "HR"
        INVENTORY = "INVENTORY", "Inventory/Warehouse"
        DELIVERY = "DELIVERY", "Delivery"
        FINANCE = "FINANCE", "Finance/Accounts"
        SUPERVISOR = "SUPERVISOR", "Factory Supervisor"

    role = models.CharField(
        max_length=20,
        choices=Role.choices,
        default=Role.SUPERVISOR,
        help_text="Determines which modules and actions this user can access.",
    )
    phone_number = models.CharField(max_length=20, blank=True)

    def __str__(self) -> str:
        return f"{self.get_full_name() or self.username} ({self.get_role_display()})"

    @property
    def is_admin_role(self) -> bool:
        """Convenience check used in views/templates for admin-gated actions."""
        return self.role == self.Role.ADMIN

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)
        role_to_group = {
            self.Role.ADMIN: "Admin",
            self.Role.HR: "HR",
            self.Role.INVENTORY: "Inventory",
            self.Role.DELIVERY: "Delivery",
            self.Role.FINANCE: "Finance",
            self.Role.SUPERVISOR: "Supervisor",
        }
        group_name = role_to_group.get(self.role)
        self.groups.clear()
        if group_name:
            group, _ = Group.objects.get_or_create(name=group_name)
            self.groups.add(group)