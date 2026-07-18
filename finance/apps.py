"""finance/apps.py"""

from django.apps import AppConfig


class FinanceConfig(AppConfig):
    default_auto_field = "django.db.models.BigAutoField"
    name = "finance"

    def ready(self):
        import finance.integrations  # noqa: F401 — registers the signal handlers