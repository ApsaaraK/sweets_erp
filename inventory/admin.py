from django.contrib import admin

from .models import (
    Supplier,
    RawMaterial,
    PurchaseOrder,
    PurchaseOrderItem,
    StockMovement,
    Warehouse,
    Product,
    Recipe,
    ProductionBatch,
    FinishedGoodsStock,
    FinishedGoodsMovement,
    DispatchOrder,

)


# -------------------------
# Supplier
# -------------------------

@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "contact_person", "phone")
    search_fields = ("name", "contact_person", "phone")


# -------------------------
# Raw Materials
# -------------------------

@admin.register(RawMaterial)
class RawMaterialAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "barcode",
        "category",
        "unit_of_measure",
        "current_stock_quantity",
        "reorder_level",
        "unit_cost",
        "is_below_reorder_level",
    )

    list_filter = (
        "category",
        "unit_of_measure",
        "supplier",
    )

    search_fields = (
        "name",
        "barcode",
    )

    readonly_fields = (
        "current_stock_quantity",
    )

    @admin.display(boolean=True, description="Low stock")
    def is_below_reorder_level(self, obj):
        return obj.is_below_reorder_level


# -------------------------
# Purchase Orders
# -------------------------

class PurchaseOrderItemInline(admin.TabularInline):
    model = PurchaseOrderItem
    extra = 1
    autocomplete_fields = ("raw_material",)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = (
        "id",
        "supplier",
        "order_date",
        "expected_delivery_date",
        "status",
        "total_value",
    )

    list_filter = (
        "status",
        "supplier",
        "order_date",
    )

    search_fields = (
        "supplier__name",
    )

    autocomplete_fields = (
        "supplier",
    )

    inlines = [
        PurchaseOrderItemInline,
    ]


# -------------------------
# Stock Movement
# -------------------------

@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = (
        "raw_material",
        "movement_type",
        "quantity",
        "balance_after",
        "date",
        "reference",
    )

    list_filter = (
        "movement_type",
        "raw_material__category",
        "date",
    )

    search_fields = (
        "raw_material__name",
        "reference",
    )

    date_hierarchy = "date"

    readonly_fields = (
        "balance_after",
    )

    def has_change_permission(self, request, obj=None):
        return False


# -------------------------
# Warehouse
# -------------------------

@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "location",
        "is_active",
    )

    search_fields = (
        "name",
    )


# -------------------------
# Products
# -------------------------

class RecipeInline(admin.TabularInline):
    model = Recipe
    extra = 1
    autocomplete_fields = (
        "raw_material",
    )


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = (
        "name",
        "sku",
        "barcode",
        "category",
        "packing_size",
        "selling_price",
        "standard_batch_yield",
    )

    list_filter = (
        "category",
        "unit_of_measure",
    )

    search_fields = (
        "name",
        "sku",
        "barcode",
    )

    inlines = [
        RecipeInline,
    ]


# -------------------------
# Production
# -------------------------

@admin.register(ProductionBatch)
class ProductionBatchAdmin(admin.ModelAdmin):
    list_display = (
        "batch_number",
        "product",
        "production_date",
        "quantity_produced",
        "status",
        "warehouse",
        "cost_per_unit",
    )

    list_filter = (
        "status",
        "product",
        "warehouse",
        "production_date",
    )

    search_fields = (
        "batch_number",
    )

    readonly_fields = (
        "batch_number",
    )

    autocomplete_fields = (
        "product",
        "produced_by",
        "warehouse",
    )

    @admin.display(description="Cost/unit")
    def cost_per_unit(self, obj):
        if obj.status == obj.Status.COMPLETED:
            return obj.cost_per_unit
        return "—"


# -------------------------
# Finished Goods
# -------------------------

@admin.register(FinishedGoodsStock)
class FinishedGoodsStockAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "warehouse",
        "batch_number",
        "current_quantity",
        "expiry_date",
    )

    list_filter = (
        "warehouse",
        "product",
    )

    search_fields = (
        "product__name",
        "batch_number",
    )


@admin.register(FinishedGoodsMovement)
class FinishedGoodsMovementAdmin(admin.ModelAdmin):
    list_display = (
        "product",
        "warehouse",
        "movement_type",
        "quantity",
        "balance_after",
        "date",
        "reference",
    )

    list_filter = (
        "movement_type",
        "warehouse",
        "date",
    )

    search_fields = (
        "product__name",
        "reference",
    )

    date_hierarchy = "date"

    def has_change_permission(self, request, obj=None):
        return False


# -------------------------
# Dispatch Orders
# -------------------------
@admin.register(DispatchOrder)
class DispatchOrderAdmin(admin.ModelAdmin):
    list_display = ("order_number", "product", "quantity", "destination", "warehouse", "status", "created_date")
    list_filter = ("status", "warehouse", "created_date")
    search_fields = ("order_number", "destination")
    readonly_fields = ("order_number",)
    autocomplete_fields = ("product", "warehouse")
