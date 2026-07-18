"""
accounts/admin.py

Registers the custom User model with Django admin, using UserAdmin as a
base so password hashing, "change password" links, and permission widgets
keep working exactly as they do for the default User.
"""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin

from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    """Admin config for the custom User model, adding `role` to list/edit views."""

    list_display = ("username", "email", "first_name", "last_name", "role", "is_staff", "is_active")
    list_filter = ("role", "is_staff", "is_active")
    search_fields = ("username", "email", "first_name", "last_name")

    # Extend the default fieldsets with our custom field
    fieldsets = BaseUserAdmin.fieldsets + (
        ("ERP Role", {"fields": ("role", "phone_number")}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ("ERP Role", {"fields": ("role", "phone_number")}),
    )