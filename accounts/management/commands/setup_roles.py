"""
accounts/management/commands/setup_roles.py

Creates/updates Django Groups matching each User.Role, with sensible
default model permissions per app. Run via:
    python manage.py setup_roles
Idempotent — safe to re-run after adding new models.
"""

from django.contrib.auth.models import Group, Permission
from django.core.management.base import BaseCommand


def perms_for_apps(app_labels, actions=("add", "change", "view", "delete")):
    """Returns Permission queryset for given app labels and CRUD actions."""
    perms = Permission.objects.none()
    for app_label in app_labels:
        for action in actions:
            perms |= Permission.objects.filter(content_type__app_label=app_label, codename__startswith=f"{action}_")
    return perms


class Command(BaseCommand):
    help = "Creates/updates permission groups matching each User.Role."

    def handle(self, *args, **options):
        # Admin — full access to everything.
        admin_group, _ = Group.objects.get_or_create(name="Admin")
        admin_group.permissions.set(Permission.objects.all())

        # HR — full CRUD on hr_payroll, no access to finance or inventory.
        hr_group, _ = Group.objects.get_or_create(name="HR")
        hr_group.permissions.set(perms_for_apps(["hr_payroll"]))

        # Inventory — full CRUD on inventory, view-only on hr_payroll
        # (Employee list, needed to assign produced_by on ProductionBatch).
        inventory_group, _ = Group.objects.get_or_create(name="Inventory")
        inventory_group.permissions.set(
            perms_for_apps(["inventory"]) | perms_for_apps(["hr_payroll"], actions=("view",))
        )

        # Finance — full CRUD on finance, view-only on hr_payroll and
        # inventory (needed to see PayrollBatch/PurchaseOrder linkage).
        finance_group, _ = Group.objects.get_or_create(name="Finance")
        finance_group.permissions.set(
            perms_for_apps(["finance"])
            | perms_for_apps(["hr_payroll", "inventory"], actions=("view",))
        )

        # Supervisor — view-only on hr_payroll (attendance) and inventory
        # (production batches) — factory floor oversight, no editing.
        supervisor_group, _ = Group.objects.get_or_create(name="Supervisor")
        supervisor_group.permissions.set(perms_for_apps(["hr_payroll", "inventory"], actions=("view",)))

        self.stdout.write(self.style.SUCCESS("Role groups created/updated: Admin, HR, Inventory, Finance, Supervisor"))