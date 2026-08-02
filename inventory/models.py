"""
inventory/models.py

Raw material inventory tracking, production, finished goods, dispatch,
and barcode support for sweets_erp.
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

from hr_payroll.models import Employee


class BarcodeSequence(models.Model):
    """
    One row per prefix (RM, FG), tracking the last-used sequence number
    for auto-generated barcodes. A dedicated counter table avoids racing
    on COUNT(*)/MAX(id) under concurrent saves.
    """

    prefix = models.CharField(max_length=10, unique=True)
    last_number = models.PositiveIntegerField(default=0)

    def __str__(self):
        return f"{self.prefix}: {self.last_number}"


@transaction.atomic
def generate_barcode_value(prefix: str) -> str:
    """Returns the next sequential code for the given prefix, e.g. 'RM-000123'."""
    seq, _ = BarcodeSequence.objects.select_for_update().get_or_create(prefix=prefix)
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return f"{prefix}-{seq.last_number:06d}"


class Supplier(models.Model):
    """A raw material vendor."""

    name = models.CharField(max_length=150)
    contact_person = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=20)
    address = models.TextField(blank=True)
    materials_supplied = models.CharField(
        max_length=255,
        blank=True,
        help_text="Free-text summary, e.g. 'Sugar, Ghee, Packaging boxes'. See RawMaterial for the queryable link.",
    )

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class RawMaterial(models.Model):
    """
    A raw material tracked in inventory. current_stock_quantity is
    READ-ONLY from the admin/API perspective — it's maintained exclusively
    by StockMovement.save().
    """

    class Unit(models.TextChoices):
        KG = "KG", "Kilogram"
        G = "G", "Gram"
        LITRE = "LITRE", "Litre"
        UNIT = "UNIT", "Unit"

    class Category(models.TextChoices):
        SUGAR = "SUGAR", "Sugar"
        FLOUR = "FLOUR", "Flour"
        GHEE = "GHEE", "Ghee"
        PACKAGING = "PACKAGING", "Packaging"
        FLAVORING = "FLAVORING", "Flavoring"
        OTHER = "OTHER", "Other"

    name = models.CharField(max_length=150)
    barcode = models.CharField(
        max_length=64, unique=True, null=True, blank=True, db_index=True,
        help_text="Scanned or printed barcode. Auto-generated (RM-######) if left blank on save.",
    )
    unit_of_measure = models.CharField(max_length=10, choices=Unit.choices)
    category = models.CharField(max_length=20, choices=Category.choices)
    reorder_level = models.DecimalField(max_digits=10, decimal_places=2)
    current_stock_quantity = models.DecimalField(
        max_digits=12, decimal_places=3, default=0, editable=False,
        help_text="Derived from StockMovement history. Never set this directly — create a StockMovement instead.",
    )
    unit_cost = models.DecimalField(
        max_digits=10, decimal_places=3,
        help_text="Latest purchase price per unit — updated when a PurchaseOrderItem is received.",
    )
    supplier = models.ForeignKey(
        Supplier, on_delete=models.SET_NULL, null=True, blank=True, related_name="raw_materials",
        help_text="Primary/preferred supplier for this material.",
    )

    class Meta:
        ordering = ["category", "name"]
        constraints = [
            models.CheckConstraint(condition=models.Q(current_stock_quantity__gte=0), name="raw_material_stock_non_negative"),
            models.CheckConstraint(condition=models.Q(reorder_level__gte=0), name="raw_material_reorder_non_negative"),
            models.CheckConstraint(condition=models.Q(unit_cost__gte=0), name="raw_material_unit_cost_non_negative"),
        ]

    def __str__(self):
        return f"{self.name} ({self.get_unit_of_measure_display()})"

    def clean(self):
        if self.reorder_level < 0:
            raise ValidationError("Reorder level cannot be negative.")

    def save(self, *args, **kwargs):
        if not self.barcode:
            self.barcode = generate_barcode_value("RM")
        super().save(*args, **kwargs)

    @property
    def is_below_reorder_level(self):
        return self.current_stock_quantity < self.reorder_level


class PurchaseOrder(models.Model):
    """A purchase order raised against a supplier."""

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        RECEIVED = "RECEIVED", "Received"
        CANCELLED = "CANCELLED", "Cancelled"

    supplier = models.ForeignKey(Supplier, on_delete=models.PROTECT, related_name="purchase_orders")
    order_date = models.DateField()
    expected_delivery_date = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.PENDING)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="purchase_orders_created"
    )

    class Meta:
        ordering = ["-order_date"]

    def __str__(self):
        return f"PO#{self.pk} — {self.supplier.name} ({self.get_status_display()})"

    @property
    def total_value(self):
        return self.items.aggregate(
            total=models.Sum(models.F("quantity_ordered") * models.F("unit_price"))
        )["total"] or 0


class PurchaseOrderItem(models.Model):
    """One line item within a purchase order."""

    purchase_order = models.ForeignKey(PurchaseOrder, on_delete=models.CASCADE, related_name="items")
    raw_material = models.ForeignKey(RawMaterial, on_delete=models.PROTECT, related_name="po_items")
    quantity_ordered = models.DecimalField(max_digits=10, decimal_places=3)
    unit_price = models.DecimalField(max_digits=10, decimal_places=3)
    quantity_received = models.DecimalField(
        max_digits=10, decimal_places=3, default=0,
        help_text="Set this when goods arrive. Saving a non-zero increase here creates a StockMovement automatically.",
    )

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["purchase_order", "raw_material"], name="unique_material_per_po"),
            models.CheckConstraint(condition=models.Q(quantity_received__lte=models.F("quantity_ordered")), name="po_item_received_not_exceed_ordered"),
        ]

    def __str__(self):
        return f"{self.raw_material.name} x {self.quantity_ordered} ({self.purchase_order})"

    @property
    def line_total(self):
        return self.quantity_ordered * self.unit_price

    def clean(self):
        if self.quantity_received > self.quantity_ordered:
            raise ValidationError("Quantity received cannot exceed quantity ordered.")

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        previous_received = 0
        if not is_new:
            previous_received = PurchaseOrderItem.objects.get(pk=self.pk).quantity_received

        self.full_clean()
        super().save(*args, **kwargs)

        delta = self.quantity_received - previous_received
        if delta > 0:
            StockMovement.objects.create(
                raw_material=self.raw_material,
                movement_type=StockMovement.MovementType.PURCHASE_IN,
                quantity=delta,
                reference=f"PO#{self.purchase_order.pk}",
            )
            with transaction.atomic():
                material = RawMaterial.objects.select_for_update().get(pk=self.raw_material_id)
                material.unit_cost = self.unit_price
                material.save(update_fields=["unit_cost"])


class StockMovement(models.Model):
    """
    The single ledger every raw material stock change flows through.
    Immutable — corrections are a new ADJUSTMENT movement, not edits.
    """

    class MovementType(models.TextChoices):
        PURCHASE_IN = "PURCHASE_IN", "Purchase-In"
        PRODUCTION_OUT = "PRODUCTION_OUT", "Production-Out"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment"
        WASTAGE = "WASTAGE", "Wastage"

    raw_material = models.ForeignKey(RawMaterial, on_delete=models.PROTECT, related_name="stock_movements")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.DecimalField(
        max_digits=10, decimal_places=3,
        help_text="Positive for stock IN (purchase, positive adjustment), negative for stock OUT (production, wastage, negative adjustment).",
    )
    date = models.DateTimeField(auto_now_add=True)
    reference = models.CharField(max_length=100, blank=True)
    balance_after = models.DecimalField(max_digits=12, decimal_places=3, editable=False)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="stock_movements_recorded"
    )

    class Meta:
        ordering = ["-date"]
        indexes = [
            models.Index(fields=["raw_material", "date"], name="stockmovement_matdate_idx"),
            models.Index(fields=["reference"], name="stockmovement_reference_idx"),
        ]

    def __str__(self):
        return f"{self.raw_material.name}: {self.quantity:+} ({self.get_movement_type_display()})"

    def clean(self):
        out_types = {self.MovementType.PRODUCTION_OUT, self.MovementType.WASTAGE}
        if self.movement_type in out_types and self.quantity > 0:
            raise ValidationError(f"{self.get_movement_type_display()} movements must have a negative quantity.")
        if self.movement_type == self.MovementType.PURCHASE_IN and self.quantity < 0:
            raise ValidationError("Purchase-In movements must have a positive quantity.")

    @transaction.atomic
    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("StockMovement records are immutable once created — create a new ADJUSTMENT instead of editing.")

        self.full_clean()
        material = RawMaterial.objects.select_for_update().get(pk=self.raw_material_id)
        new_balance = material.current_stock_quantity + self.quantity

        if new_balance < 0:
            raise ValidationError(
                f"Insufficient stock for {material.name}: have {material.current_stock_quantity}, "
                f"this movement needs {abs(self.quantity)}."
            )

        material.current_stock_quantity = new_balance
        self.balance_after = new_balance
        material.save(update_fields=["current_stock_quantity"])
        super().save(*args, **kwargs)


def get_low_stock_materials():
    """Raw materials at or below reorder level."""
    return RawMaterial.objects.filter(current_stock_quantity__lte=models.F("reorder_level"))


class Warehouse(models.Model):
    """A physical stock location. Multiple warehouses supported."""

    name = models.CharField(max_length=100)
    location = models.CharField(max_length=255, blank=True)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class Product(models.Model):
    """A finished good the factory produces and sells."""

    class Unit(models.TextChoices):
        KG = "KG", "Kilogram"
        G = "G", "Gram"
        LITRE = "LITRE", "Litre"
        UNIT = "UNIT", "Unit"

    name = models.CharField(max_length=150)
    sku = models.CharField(max_length=30, unique=True, verbose_name="SKU")
    barcode = models.CharField(
        max_length=64, unique=True, null=True, blank=True, db_index=True,
        help_text="Scanned or printed barcode. Auto-generated (FG-######) if left blank on save.",
    )
    category = models.CharField(max_length=100)
    unit_of_measure = models.CharField(max_length=10, choices=Unit.choices)
    packing_size = models.CharField(max_length=50, help_text="e.g. '250g pack', '1kg box'")
    shelf_life_days = models.PositiveIntegerField()
    selling_price = models.DecimalField(max_digits=10, decimal_places=2)
    standard_batch_yield = models.PositiveIntegerField(
        default=1,
        help_text="How many units ONE full recipe/BOM batch produces.",
    )

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return f"{self.name} ({self.sku})"

    def save(self, *args, **kwargs):
        if not self.barcode:
            self.barcode = generate_barcode_value("FG")
        super().save(*args, **kwargs)


class Recipe(models.Model):
    """One BOM line: how much of a raw material one standard batch of a product needs."""

    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="recipe_lines")
    raw_material = models.ForeignKey(RawMaterial, on_delete=models.PROTECT, related_name="used_in_recipes")
    quantity_required_per_batch = models.DecimalField(max_digits=10, decimal_places=3)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "raw_material"], name="unique_material_per_recipe"),
        ]

    def __str__(self):
        return f"{self.product.name}: {self.quantity_required_per_batch} {self.raw_material.get_unit_of_measure_display()} {self.raw_material.name}"


class ProductionBatch(models.Model):
    """One production run. Completing it deducts raw materials and credits finished goods."""

    class Status(models.TextChoices):
        IN_PROGRESS = "IN_PROGRESS", "In-Progress"
        COMPLETED = "COMPLETED", "Completed"
        QC_FAILED = "QC_FAILED", "QC-Failed"

    batch_number = models.CharField(max_length=30, unique=True, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="production_batches")
    production_date = models.DateField()
    quantity_produced = models.PositiveIntegerField()
    produced_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, related_name="production_batches")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="production_batches")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.IN_PROGRESS)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-production_date"]

    def __str__(self):
        return f"{self.batch_number} — {self.product.name} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.batch_number:
            count = ProductionBatch.objects.filter(product=self.product).count() + 1
            self.batch_number = f"BATCH-{self.production_date.strftime('%Y%m%d')}-{count:03d}"
        super().save(*args, **kwargs)

    @property
    def scale_factor(self):
        return Decimal(self.quantity_produced) / Decimal(self.product.standard_batch_yield)

    @property
    def batch_cost(self):
        movements = StockMovement.objects.filter(
            reference=self.batch_number, movement_type=StockMovement.MovementType.PRODUCTION_OUT
        )
        return sum(abs(m.quantity) * m.raw_material.unit_cost for m in movements)

    @property
    def cost_per_unit(self):
        if not self.quantity_produced:
            return Decimal("0")
        return (self.batch_cost / Decimal(self.quantity_produced)).quantize(Decimal("0.01"))


class FinishedGoodsMovement(models.Model):
    """Immutable ledger for finished goods — same pattern as StockMovement, but for Product."""

    class MovementType(models.TextChoices):
        PRODUCTION_IN = "PRODUCTION_IN", "Production-In"
        DISPATCH_OUT = "DISPATCH_OUT", "Dispatch-Out"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment"
        WASTAGE = "WASTAGE", "Wastage"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="fg_movements")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="fg_movements")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.IntegerField(help_text="Positive for IN, negative for OUT.")
    date = models.DateTimeField(auto_now_add=True)
    reference = models.CharField(max_length=100, blank=True)
    balance_after = models.IntegerField(editable=False)

    class Meta:
        ordering = ["-date"]
        indexes = [models.Index(fields=["product", "warehouse", "date"], name="fgmove_product_wh_date_idx")]

    def __str__(self):
        return f"{self.product.name} @ {self.warehouse.name}: {self.quantity:+}"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("FinishedGoodsMovement records are immutable.")
        super().save(*args, **kwargs)


class FinishedGoodsStock(models.Model):
    """Cached current quantity per product + warehouse + batch."""

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="stock_records")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="stock_records")
    batch_number = models.CharField(max_length=30)
    current_quantity = models.PositiveIntegerField(default=0, editable=False)
    expiry_date = models.DateField()

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["product", "warehouse", "batch_number"], name="unique_stock_per_batch_per_warehouse"),
        ]
        ordering = ["expiry_date"]

    def __str__(self):
        return f"{self.product.name} — {self.batch_number} @ {self.warehouse.name}: {self.current_quantity}"


@transaction.atomic
def complete_production_batch(batch: ProductionBatch):
    """
    Completes a ProductionBatch: locks + validates raw material sufficiency,
    deducts via StockMovement, credits FinishedGoodsStock/Movement, marks COMPLETED.
    Raises ValidationError with no changes made if any material is short.
    """
    if batch.status != ProductionBatch.Status.IN_PROGRESS:
        raise ValidationError(f"Only IN_PROGRESS batches can be completed (current: {batch.get_status_display()}).")

    recipe_lines = list(batch.product.recipe_lines.select_related("raw_material"))
    if not recipe_lines:
        raise ValidationError(f"{batch.product.name} has no recipe/BOM defined.")

    material_ids = sorted(line.raw_material_id for line in recipe_lines)
    locked_materials = {m.pk: m for m in RawMaterial.objects.select_for_update().filter(pk__in=material_ids)}

    scale = batch.scale_factor
    shortages, required = [], {}
    for line in recipe_lines:
        needed = line.quantity_required_per_batch * scale
        material = locked_materials[line.raw_material_id]
        required[line.raw_material_id] = (material, needed)
        if material.current_stock_quantity < needed:
            shortages.append(f"{material.name}: need {needed}, have {material.current_stock_quantity}")

    if shortages:
        raise ValidationError("Insufficient raw material stock: " + "; ".join(shortages))

    for raw_material, needed in required.values():
        StockMovement.objects.create(
            raw_material=raw_material, movement_type=StockMovement.MovementType.PRODUCTION_OUT,
            quantity=-needed, reference=batch.batch_number,
        )

    expiry = batch.production_date + timedelta(days=batch.product.shelf_life_days)
    stock_record, _ = FinishedGoodsStock.objects.get_or_create(
        product=batch.product, warehouse=batch.warehouse, batch_number=batch.batch_number,
        defaults={"expiry_date": expiry},
    )
    stock_record.current_quantity += batch.quantity_produced
    stock_record.save(update_fields=["current_quantity"])

    fg_movement = FinishedGoodsMovement(
        product=batch.product, warehouse=batch.warehouse,
        movement_type=FinishedGoodsMovement.MovementType.PRODUCTION_IN,
        quantity=batch.quantity_produced, reference=batch.batch_number,
    )
    fg_movement.balance_after = stock_record.current_quantity
    fg_movement.save()

    batch.status = ProductionBatch.Status.COMPLETED
    batch.save(update_fields=["status"])
    return batch


class DispatchOrder(models.Model):
    """
    The handoff point to the delivery module. One product per order.
    delivery.DeliveryTripItem links here via its dispatch_order FK.
    """

    class Status(models.TextChoices):
        PENDING = "PENDING", "Pending"
        ASSIGNED_TO_DELIVERY = "ASSIGNED_TO_DELIVERY", "Assigned-to-Delivery"
        DISPATCHED = "DISPATCHED", "Dispatched"
        DELIVERED = "DELIVERED", "Delivered"
        CANCELLED = "CANCELLED", "Cancelled"

    order_number = models.CharField(max_length=30, unique=True, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="dispatch_orders")
    quantity = models.PositiveIntegerField()
    destination = models.CharField(max_length=255, help_text="Customer name / delivery destination summary.")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="dispatch_orders")
    status = models.CharField(max_length=25, choices=Status.choices, default=Status.PENDING)
    created_date = models.DateField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="dispatch_orders_created")

    class Meta:
        ordering = ["-created_date"]

    def __str__(self):
        return f"{self.order_number} — {self.product.name} x {self.quantity} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.order_number:
            count = DispatchOrder.objects.count() + 1
            self.order_number = f"DO-{count:06d}"
        super().save(*args, **kwargs)


@transaction.atomic
def dispatch_stock(dispatch_order: DispatchOrder):
    """
    Moves a DispatchOrder to DISPATCHED: locks + picks stock FIFO by
    expiry date, validates sufficient quantity, decrements
    FinishedGoodsStock, logs a DISPATCH_OUT movement.
    """
    if dispatch_order.status not in (DispatchOrder.Status.PENDING, DispatchOrder.Status.ASSIGNED_TO_DELIVERY):
        raise ValidationError(f"Cannot dispatch from status {dispatch_order.get_status_display()}.")

    stock_rows = list(
        FinishedGoodsStock.objects.select_for_update()
        .filter(product=dispatch_order.product, warehouse=dispatch_order.warehouse, current_quantity__gt=0)
        .order_by("expiry_date")
    )
    available = sum(row.current_quantity for row in stock_rows)
    if available < dispatch_order.quantity:
        raise ValidationError(f"Insufficient finished goods stock: need {dispatch_order.quantity}, have {available}.")

    remaining = dispatch_order.quantity
    for row in stock_rows:
        if remaining <= 0:
            break
        take = min(row.current_quantity, remaining)
        row.current_quantity -= take
        row.save(update_fields=["current_quantity"])
        remaining -= take

        movement = FinishedGoodsMovement(
            product=dispatch_order.product, warehouse=dispatch_order.warehouse,
            movement_type=FinishedGoodsMovement.MovementType.DISPATCH_OUT,
            quantity=-take, reference=f"{dispatch_order.order_number} ({row.batch_number})",
        )
        movement.balance_after = row.current_quantity
        movement.save()

    dispatch_order.status = DispatchOrder.Status.DISPATCHED
    dispatch_order.save(update_fields=["status"])
    return dispatch_order

# inventory/models.py — modify StockMovement.save()

@transaction.atomic
def save(self, *args, **kwargs):
    if self.pk is not None:
        raise ValidationError("StockMovement records are immutable once created — create a new ADJUSTMENT instead of editing.")

    self.full_clean()
    material = RawMaterial.objects.select_for_update().get(pk=self.raw_material_id)
    new_balance = material.current_stock_quantity + self.quantity

    if new_balance < 0:
        raise ValidationError(
            f"Insufficient stock for {material.name}: have {material.current_stock_quantity}, "
            f"this movement needs {abs(self.quantity)}."
        )

    was_below_reorder = material.current_stock_quantity <= material.reorder_level
    material.current_stock_quantity = new_balance
    self.balance_after = new_balance
    material.save(update_fields=["current_stock_quantity"])
    super().save(*args, **kwargs)

    # --- LOW_STOCK notification trigger ---
    is_below_reorder = new_balance <= material.reorder_level
    from notifications.models import NotificationDedupe
    from notifications.services import create_notification

    dedupe_key = f"rawmaterial:{material.id}"
    if is_below_reorder and not was_below_reorder:
        # Just crossed below threshold — notify and mark active.
        dedupe, _ = NotificationDedupe.objects.get_or_create(
            category="LOW_STOCK", dedupe_key=dedupe_key, defaults={"is_active": True}
        )
        if not dedupe.is_active:
            dedupe.is_active = True
            dedupe.save(update_fields=["is_active"])
            create_notification(
                category="LOW_STOCK", title=f"Low stock: {material.name}",
                message=f"{material.name} is at {new_balance} {material.get_unit_of_measure_display()}, at or below reorder level {material.reorder_level}.",
                source_object=material, severity="WARNING",
            )
        elif dedupe._state.adding is False and dedupe.last_notified_at is None:
            pass  # already handled by get_or_create default
    elif is_below_reorder and was_below_reorder:
        pass  # still low, already notified — no spam
    elif not is_below_reorder and was_below_reorder:
        # Recovered above threshold — clear dedupe so a future drop re-notifies.
        NotificationDedupe.objects.filter(category="LOW_STOCK", dedupe_key=dedupe_key).update(is_active=False)

# --- LOW_STOCK notification trigger (cleaner version) ---
    is_below_reorder = new_balance <= material.reorder_level
    from notifications.models import NotificationDedupe
    from notifications.services import create_notification

    dedupe_key = f"rawmaterial:{material.id}"
    dedupe, created = NotificationDedupe.objects.get_or_create(
        category="LOW_STOCK", dedupe_key=dedupe_key, defaults={"is_active": False}
    )

    if is_below_reorder and not dedupe.is_active:
        dedupe.is_active = True
        dedupe.save(update_fields=["is_active"])
        create_notification(
            category="LOW_STOCK", title=f"Low stock: {material.name}",
            message=f"{material.name} is at {new_balance} {material.get_unit_of_measure_display()}, at or below reorder level {material.reorder_level}.",
            source_object=material, severity="WARNING",
        )
    elif not is_below_reorder and dedupe.is_active:
        dedupe.is_active = False
        dedupe.save(update_fields=["is_active"])

# delivery/models.py — add this new model

