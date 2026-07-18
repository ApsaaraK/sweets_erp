# accounts/middleware.py

class ModuleAccessMiddleware:
    """
    Blocks entire URL prefixes by role as a backstop. Not a substitute
    for role_required on individual views — this just catches anything
    a decorator was accidentally left off.
    """
    PREFIX_ROLES = {
        "/finance/": {"ADMIN", "FINANCE"},
        "/hr_payroll/payroll/": {"ADMIN", "HR"},
    }

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated and not request.user.is_superuser:
            for prefix, allowed_roles in self.PREFIX_ROLES.items():
                if request.path.startswith(prefix) and request.user.role not in allowed_roles:
                    from django.core.exceptions import PermissionDenied
                    raise PermissionDenied("You don't have access to this section.")
        return self.get_response(request)