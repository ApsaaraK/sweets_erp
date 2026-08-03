from decimal import Decimal

from django.test import TestCase

from accounts.models import User
from inventory.models import RawMaterial, StockMovement
from notifications.models import Notification


class LowStockNotificationTests(TestCase):
    """
    Directly tests that crossing below reorder_level fires exactly one
    notification, staying low doesn't re-fire, and recovering + dropping
    again does re-fire.
    """

    def setUp(self):
        # create_notification() needs at least one recipient whose role
        # maps to LOW_STOCK in ROLE_CATEGORY_DEFAULTS (Admin/Inventory/Supervisor).
        self.admin_user = User.objects.create_user(username="admin_test", password="x", role=User.Role.ADMIN)

        self.material = RawMaterial.objects.create(
            name="Test Material", unit_of_measure="KG", category="SUGAR",
            reorder_level=Decimal("10"), unit_cost=Decimal("100"),
        )
        StockMovement.objects.create(raw_material=self.material, movement_type="PURCHASE_IN", quantity=Decimal("20"))

    def test_crossing_below_reorder_fires_one_notification(self):
        StockMovement.objects.create(raw_material=self.material, movement_type="ADJUSTMENT", quantity=Decimal("-15"))
        self.assertEqual(Notification.objects.filter(category="LOW_STOCK").count(), 1)

    def test_staying_low_does_not_refire(self):
        StockMovement.objects.create(raw_material=self.material, movement_type="ADJUSTMENT", quantity=Decimal("-15"))
        StockMovement.objects.create(raw_material=self.material, movement_type="ADJUSTMENT", quantity=Decimal("-1"))
        self.assertEqual(Notification.objects.filter(category="LOW_STOCK").count(), 1)

    def test_recovery_then_drop_again_refires(self):
        StockMovement.objects.create(raw_material=self.material, movement_type="ADJUSTMENT", quantity=Decimal("-15"))
        StockMovement.objects.create(raw_material=self.material, movement_type="PURCHASE_IN", quantity=Decimal("20"))
        StockMovement.objects.create(raw_material=self.material, movement_type="ADJUSTMENT", quantity=Decimal("-15"))
        self.assertEqual(Notification.objects.filter(category="LOW_STOCK").count(), 2)