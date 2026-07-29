"""
inventory/models.py

Raw material inventory tracking for sweets_erp — suppliers, purchase orders,
and a stock movement ledger. current_stock_quantity is a cached/derived
value, never edited directly; see StockMovement.save() and the explanation
below the code.
"""

from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

from hr_payroll.models import Employee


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
    by StockMovement.save(). See the explanation below the code for why.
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
    unit_of_measure = models.CharField(max_length=10, choices=Unit.choices)
    category = models.CharField(max_length=20, choices=Category.choices)
    reorder_level = models.DecimalField(max_digits=10, decimal_places=2)
    current_stock_quantity = models.DecimalField(
        max_digits=12,
        decimal_places=3,
        default=0,
        editable=False,
        help_text="Derived from StockMovement history. Never set this directly — create a StockMovement instead.",
    )
    unit_cost = models.DecimalField(
        max_digits=10, decimal_places=3,
        help_text="Latest purchase price per unit — updated when a PurchaseOrderItem is received.",
    )
    # Add to RawMaterial, right after unit_cost:
    barcode = models.CharField(
    max_length=64, unique=True, null=True, blank=True,
    help_text="Scanned or printed barcode/SKU for this raw material. Optional — not all materials need one.",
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
        """
        On receiving stock (quantity_received increases), creates a
        StockMovement for the delta and updates the material's unit_cost
        to this line's price (latest purchase price), under the same
        row lock to avoid a lost-update race on concurrent receiving.
        """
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
    The single ledger every stock change flows through. Never delete or
    hand-edit rows here in production — corrections should be a new
    ADJUSTMENT movement, keeping the history intact.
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
    reference = models.CharField(
        max_length=100, blank=True,
        help_text="Free-text link back to source, e.g. 'PO#14' or 'Batch#2026-07-16-A'.",
    )
    balance_after = models.DecimalField(
        max_digits=12, decimal_places=3, editable=False,
        help_text="Snapshot of current_stock_quantity immediately after this movement — set automatically.",
    )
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
        """
        Locks the RawMaterial row, re-validates sufficiency AFTER acquiring
        the lock (closing the check-then-act race), applies this movement's
        quantity to current_stock_quantity, snapshots the result into
        balance_after, then saves both records atomically.
        """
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


# --- Low-stock query -------------------------------------------------

def get_low_stock_materials():
    """
    Returns a queryset of RawMaterial rows where current stock has
    fallen at or below the reorder level. Use this for a dashboard
    widget or an alert email job.
    """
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
    # Add to Product, right after sku (a barcode is often different from your internal SKU
# — SKU is your own code, barcode is what a scanner reads off a physical label):
    barcode = models.CharField(
    max_length=64, unique=True, null=True, blank=True,
    help_text="Scanned or printed barcode for this product. Optional.",
    )
    category = models.CharField(max_length=100)
    unit_of_measure = models.CharField(max_length=10, choices=Unit.choices)
    packing_size = models.CharField(max_length=50, help_text="e.g. '250g pack', '1kg box'")
    shelf_life_days = models.PositiveIntegerField()
    selling_price = models.DecimalField(max_digits=10, decimal_places=2)
    standard_batch_yield = models.PositiveIntegerField(
        default=1,
        help_text="How many units ONE full recipe/BOM batch produces. Used to scale raw material consumption when actual quantity_produced differs from this.",
    )

    class Meta:
        ordering = ["category", "name"]

    def __str__(self):
        return f"{self.name} ({self.sku})"


class Recipe(models.Model):
    """
    One BOM line: how much of a raw material is needed to produce
    ONE standard batch (Product.standard_batch_yield units) of a product.
    """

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
    """
    One production run. Stays editable while In-Progress; completing it
    (via complete_production_batch(), not save()) deducts raw materials
    and credits finished goods — see the service function below.
    """

    class Status(models.TextChoices):
        IN_PROGRESS = "IN_PROGRESS", "In-Progress"
        COMPLETED = "COMPLETED", "Completed"
        QC_FAILED = "QC_FAILED", "QC-Failed"

    batch_number = models.CharField(max_length=30, unique=True, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="production_batches")
    production_date = models.DateField()
    quantity_produced = models.PositiveIntegerField()
    produced_by = models.ForeignKey(Employee, on_delete=models.SET_NULL, null=True, related_name="production_batches")
    warehouse = models.ForeignKey(
        Warehouse, on_delete=models.PROTECT, related_name="production_batches",
        help_text="Destination warehouse for the finished goods once this batch completes.",
    )
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.IN_PROGRESS)
    notes = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["-production_date"]

    def __str__(self):
        return f"{self.batch_number} — {self.product.name} ({self.get_status_display()})"

    def save(self, *args, **kwargs):
        if not self.batch_number:
            self.batch_number = f"BATCH-{self.production_date.strftime('%Y%m%d')}-{Product.objects.filter(pk=self.product_id).count() + ProductionBatch.objects.filter(product=self.product).count() + 1:03d}"
        super().save(*args, **kwargs)

    @property
    def scale_factor(self):
        """How many standard batches this run represents, e.g. 1.5x a normal batch."""
        return Decimal(self.quantity_produced) / Decimal(self.product.standard_batch_yield)

    @property
    def batch_cost(self):
        """
        Total raw material cost consumed by this batch, computed from
        actual StockMovement records tied to this batch (via reference),
        not recalculated from the recipe — so it reflects what was
        actually deducted, even if stock was adjusted after the fact.
        """
        movements = StockMovement.objects.filter(reference=self.batch_number, movement_type=StockMovement.MovementType.PRODUCTION_OUT)
        total = sum(abs(m.quantity) * m.raw_material.unit_cost for m in movements)
        return total

    @property
    def cost_per_unit(self):
        if not self.quantity_produced:
            return Decimal("0")
        return (self.batch_cost / Decimal(self.quantity_produced)).quantize(Decimal("0.01"))


class FinishedGoodsMovement(models.Model):
    """
    Ledger for finished goods — the equivalent of StockMovement but for
    Product instead of RawMaterial. Immutable, same pattern as StockMovement.
    """

    class MovementType(models.TextChoices):
        PRODUCTION_IN = "PRODUCTION_IN", "Production-In"
        DISPATCH_OUT = "DISPATCH_OUT", "Dispatch-Out"
        ADJUSTMENT = "ADJUSTMENT", "Adjustment"
        WASTAGE = "WASTAGE", "Wastage"
        TRANSFER = "TRANSFER", "Transfer"

    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="fg_movements")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="fg_movements")
    movement_type = models.CharField(max_length=20, choices=MovementType.choices)
    quantity = models.IntegerField(help_text="Positive for stock IN, negative for stock OUT.")
    date = models.DateTimeField(auto_now_add=True)
    reference = models.CharField(max_length=100, blank=True, help_text="e.g. batch_number or DispatchOrder id")
    balance_after = models.IntegerField(editable=False)

    class Meta:
        ordering = ["-date"]
        indexes = [
            models.Index(fields=["product", "warehouse", "date"], name="fgmovement_product_wh_date_idx"),
            models.Index(fields=["reference"], name="fgmovement_reference_idx"),
        ]

    def __str__(self):
        return f"{self.product.name} @ {self.warehouse.name}: {self.quantity:+} ({self.get_movement_type_display()})"

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ValidationError("FinishedGoodsMovement records are immutable — create a new movement instead of editing.")
        super().save(*args, **kwargs)


class FinishedGoodsStock(models.Model):
    """
    Cached current quantity per product + warehouse + batch. Same
    cached-value tradeoff as RawMaterial.current_stock_quantity — see
    the earlier explanation; the same discipline applies here.
    """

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


# --- Service functions -------------------------------------------------

@transaction.atomic
def complete_production_batch(batch: ProductionBatch):
    """
    Completes a ProductionBatch:
      1. Locks every raw material involved (in sorted pk order, to avoid
         deadlocks between concurrent batches needing overlapping materials)
      2. Validates every recipe raw material has sufficient stock
         (scaled by batch.scale_factor), under the lock
      3. Deducts raw materials via StockMovement (PRODUCTION_OUT)
      4. Credits finished goods via FinishedGoodsMovement (PRODUCTION_IN)
         and updates/creates the corresponding FinishedGoodsStock row
      5. Sets batch.status to COMPLETED

    Raises ValidationError (without making any changes) if any raw
    material is insufficient — validated up front, before any deduction,
    so a partial/inconsistent state is never created.
    """
    if batch.status != ProductionBatch.Status.IN_PROGRESS:
        raise ValidationError(f"Only IN_PROGRESS batches can be completed (current status: {batch.get_status_display()}).")

    recipe_lines = list(batch.product.recipe_lines.select_related("raw_material"))
    if not recipe_lines:
        raise ValidationError(f"{batch.product.name} has no recipe/BOM defined — cannot compute material consumption.")

    # Lock every raw material involved, in a consistent order (by pk) to
    # avoid deadlocks between concurrent batches needing overlapping materials.
    material_ids = sorted(line.raw_material_id for line in recipe_lines)
    locked_materials = {
        m.pk: m for m in RawMaterial.objects.select_for_update().filter(pk__in=material_ids)
    }

    scale = batch.scale_factor
    shortages = []
    required = {}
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
            raw_material=raw_material,
            movement_type=StockMovement.MovementType.PRODUCTION_OUT,
            quantity=-needed,
            reference=batch.batch_number,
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
    Reduces finished goods stock when dispatched. Deliberately minimal —
    a customer NAME field, not a full customer/ledger model, and
    reference_unit_price for COGS/revenue tracking only, not invoicing
    (tax, payment terms, and customer accounts live in Finance).
    """

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        DISPATCHED = "DISPATCHED", "Dispatched"
        CANCELLED = "CANCELLED", "Cancelled"

    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="dispatch_orders")
    customer_name = models.CharField(max_length=150, help_text="Reference only — full customer records live in Finance.")
    dispatch_date = models.DateField()
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="dispatch_orders_created")

    class Meta:
        ordering = ["-dispatch_date"]

    def __str__(self):
        return f"Dispatch#{self.pk} — {self.customer_name} ({self.get_status_display()})"


class DispatchOrderItem(models.Model):
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="dispatch_items")
    dispatch_order = models.ForeignKey(DispatchOrder, on_delete=models.CASCADE, related_name="items")
    quantity = models.PositiveIntegerField()
    reference_unit_price = models.DecimalField(
        max_digits=10, decimal_places=3,
        help_text="Snapshot of selling price at dispatch time, for revenue/COGS reference — not a tax invoice line.",
    )

    def __str__(self):
        return f"{self.product.name} x {self.quantity}"


@transaction.atomic
def dispatch_stock(dispatch_order: DispatchOrder):
    """
    Dispatches a DRAFT DispatchOrder: for each item, LOCKS and picks stock
    FIFO by expiry date across FinishedGoodsStock rows at the order's
    warehouse, validates sufficient total quantity exists, then creates
    FinishedGoodsMovement (DISPATCH_OUT) entries and decrements stock.
    Raises ValidationError without changes if any product is short.
    """
    if dispatch_order.status != DispatchOrder.Status.DRAFT:
        raise ValidationError(f"Only DRAFT dispatch orders can be dispatched (current: {dispatch_order.get_status_display()}).")

    items = list(dispatch_order.items.select_related("product"))
    shortages = []
    plans = {}

    for item in items:
        stock_rows = list(
            FinishedGoodsStock.objects
            .select_for_update()
            .filter(product=item.product, warehouse=dispatch_order.warehouse, current_quantity__gt=0)
            .order_by("expiry_date")
        )
        available = sum(row.current_quantity for row in stock_rows)
        if available < item.quantity:
            shortages.append(f"{item.product.name}: need {item.quantity}, have {available}")
            continue

        remaining = item.quantity
        allocation = []
        for row in stock_rows:
            if remaining <= 0:
                break
            take = min(row.current_quantity, remaining)
            allocation.append((row, take))
            remaining -= take
        plans[item.id] = allocation

    if shortages:
        raise ValidationError("Insufficient finished goods stock: " + "; ".join(shortages))

    for item in items:
        for stock_row, take in plans[item.id]:
            stock_row.current_quantity -= take
            stock_row.save(update_fields=["current_quantity"])

            movement = FinishedGoodsMovement(
                product=item.product, warehouse=dispatch_order.warehouse,
                movement_type=FinishedGoodsMovement.MovementType.DISPATCH_OUT,
                quantity=-take, reference=f"Dispatch#{dispatch_order.pk} ({stock_row.batch_number})",
            )
            movement.balance_after = stock_row.current_quantity
            movement.save()

    dispatch_order.status = DispatchOrder.Status.DISPATCHED
    dispatch_order.save(update_fields=["status"])

    return dispatch_order