from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase, TransactionTestCase

from inventory.models import (
    Product, ProductionBatch, RawMaterial, Recipe, StockMovement, Warehouse, complete_production_batch,
)


class StockDeductionTests(TestCase):
    def setUp(self):
        self.material = RawMaterial.objects.create(
            name="Sugar", unit_of_measure=RawMaterial.Unit.KG, category=RawMaterial.Category.SUGAR,
            reorder_level=Decimal("10"), unit_cost=Decimal("250.00"),
        )
        StockMovement.objects.create(raw_material=self.material, movement_type=StockMovement.MovementType.PURCHASE_IN, quantity=Decimal("100"))

        self.product = Product.objects.create(
            name="Kalu Dodol", sku="KD-250", category="Traditional Sweets",
            unit_of_measure=Product.Unit.UNIT, packing_size="250g pack",
            shelf_life_days=30, selling_price=Decimal("350.00"), standard_batch_yield=100,
        )
        Recipe.objects.create(product=self.product, raw_material=self.material, quantity_required_per_batch=Decimal("20"))
        self.warehouse = Warehouse.objects.create(name="Main Warehouse")

    def test_completing_batch_deducts_scaled_raw_material(self):
        batch = ProductionBatch.objects.create(
            product=self.product, production_date=date(2026, 7, 16),
            quantity_produced=100, warehouse=self.warehouse,
        )
        complete_production_batch(batch)
        self.material.refresh_from_db()
        self.assertEqual(self.material.current_stock_quantity, Decimal("80"))

    def test_completing_batch_rejects_insufficient_stock(self):
        batch = ProductionBatch.objects.create(
            product=self.product, production_date=date(2026, 7, 16),
            quantity_produced=1000, warehouse=self.warehouse,
        )
        with self.assertRaises(ValidationError):
            complete_production_batch(batch)
        self.material.refresh_from_db()
        self.assertEqual(self.material.current_stock_quantity, Decimal("100"))

    def test_stock_movement_rejects_negative_balance_directly(self):
        with self.assertRaises(ValidationError):
            StockMovement.objects.create(
                raw_material=self.material, movement_type=StockMovement.MovementType.WASTAGE, quantity=Decimal("-500"),
            )


class ConcurrentStockDeductionTests(TransactionTestCase):
    """Uses TransactionTestCase so real, separate DB transactions run concurrently."""

    def setUp(self):
        self.material = RawMaterial.objects.create(
            name="Ghee", unit_of_measure=RawMaterial.Unit.KG, category=RawMaterial.Category.GHEE,
            reorder_level=Decimal("5"), unit_cost=Decimal("1200.00"),
        )
        StockMovement.objects.create(raw_material=self.material, movement_type=StockMovement.MovementType.PURCHASE_IN, quantity=Decimal("10"))

    def test_concurrent_deductions_never_go_negative(self):
        import threading

        results = []

        def deduct():
            try:
                StockMovement.objects.create(
                    raw_material=self.material, movement_type=StockMovement.MovementType.PRODUCTION_OUT, quantity=Decimal("-8"),
                )
                results.append("success")
            except ValidationError:
                results.append("rejected")

        threads = [threading.Thread(target=deduct) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        self.material.refresh_from_db()
        self.assertEqual(results.count("success"), 1)
        self.assertEqual(results.count("rejected"), 1)
        self.assertGreaterEqual(self.material.current_stock_quantity, Decimal("0"))