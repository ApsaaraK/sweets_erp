"""
accounts/decorators.py

role_required(*roles) — restricts a view to specific User.role values.
Superusers always pass, regardless of role, so there's always an escape
hatch for debugging/admin override.
"""

from functools import wraps

from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied


def role_required(*roles):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return redirect_to_login(request.get_full_path())
            if request.user.is_superuser or request.user.role in roles:
                return view_func(request, *args, **kwargs)
            raise PermissionDenied("You don't have access to this module.")
        return wrapped
    return decorator