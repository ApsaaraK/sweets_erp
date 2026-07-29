"""inventory/admin.py"""

from django.contrib import admin

from .models import PurchaseOrder, PurchaseOrderItem, RawMaterial, StockMovement, Supplier


@admin.register(Supplier)
class SupplierAdmin(admin.ModelAdmin):
    list_display = ("name", "contact_person", "phone")
    search_fields = ("name", "contact_person", "phone")


@admin.register(RawMaterial)
class RawMaterialAdmin(admin.ModelAdmin):
    list_display = (
        "name", "category", "unit_of_measure", "current_stock_quantity",
        "reorder_level", "unit_cost", "is_below_reorder_level",
    )
    list_filter = ("category", "unit_of_measure", "supplier")
    search_fields = ("name",)
    readonly_fields = ("current_stock_quantity",)

    @admin.display(boolean=True, description="Low stock")
    def is_below_reorder_level(self, obj):
        return obj.is_below_reorder_level


class PurchaseOrderItemInline(admin.TabularInline):
    model = PurchaseOrderItem
    extra = 1
    autocomplete_fields = ("raw_material",)


@admin.register(PurchaseOrder)
class PurchaseOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "supplier", "order_date", "expected_delivery_date", "status", "total_value")
    list_filter = ("status", "supplier", "order_date")
    search_fields = ("supplier__name",)
    autocomplete_fields = ("supplier",)
    inlines = [PurchaseOrderItemInline]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ("raw_material", "movement_type", "quantity", "balance_after", "date", "reference")
    list_filter = ("movement_type", "raw_material__category", "date")
    search_fields = ("raw_material__name", "reference")
    date_hierarchy = "date"
    readonly_fields = ("balance_after",)

    def has_change_permission(self, request, obj=None):
        # Ledger rows are immutable by design — no edits via admin either.
        return False
    


"""inventory/admin.py (additions)"""

from django.contrib import admin

from .models import (
    DispatchOrder, DispatchOrderItem, FinishedGoodsMovement, FinishedGoodsStock,
    ProductionBatch, Product, Recipe, Warehouse,
)


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ("name", "location", "is_active")
    search_fields = ("name",)


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    list_display = ("name", "sku", "category", "packing_size", "selling_price", "standard_batch_yield")
    list_filter = ("category", "unit_of_measure")
    search_fields = ("name", "sku")


class RecipeInline(admin.TabularInline):
    model = Recipe
    extra = 1
    autocomplete_fields = ("raw_material",)


ProductAdmin.inlines = [RecipeInline]


@admin.register(ProductionBatch)
class ProductionBatchAdmin(admin.ModelAdmin):
    list_display = ("batch_number", "product", "production_date", "quantity_produced", "status", "warehouse", "cost_per_unit")
    list_filter = ("status", "product", "warehouse", "production_date")
    search_fields = ("batch_number",)
    readonly_fields = ("batch_number",)
    autocomplete_fields = ("product", "produced_by", "warehouse")

    @admin.display(description="Cost/unit")
    def cost_per_unit(self, obj):
        return obj.cost_per_unit if obj.status == obj.Status.COMPLETED else "—"


@admin.register(FinishedGoodsStock)
class FinishedGoodsStockAdmin(admin.ModelAdmin):
    list_display = ("product", "warehouse", "batch_number", "current_quantity", "expiry_date")
    list_filter = ("warehouse", "product")
    search_fields = ("product__name", "batch_number")


@admin.register(FinishedGoodsMovement)
class FinishedGoodsMovementAdmin(admin.ModelAdmin):
    list_display = ("product", "warehouse", "movement_type", "quantity", "balance_after", "date", "reference")
    list_filter = ("movement_type", "warehouse", "date")
    search_fields = ("product__name", "reference")
    date_hierarchy = "date"

    def has_change_permission(self, request, obj=None):
        return False


class DispatchOrderItemInline(admin.TabularInline):
    model = DispatchOrderItem
    extra = 1
    autocomplete_fields = ("product",)


@admin.register(DispatchOrder)
class DispatchOrderAdmin(admin.ModelAdmin):
    list_display = ("id", "customer_name", "warehouse", "dispatch_date", "status")
    list_filter = ("status", "warehouse", "dispatch_date")
    search_fields = ("customer_name",)
    inlines = [DispatchOrderItemInline]

    # In RawMaterialAdmin, add "barcode" to search_fields and list_display:
search_fields = ("name", "barcode")
list_display = (..., "barcode")  # add alongside existing fields

# In ProductAdmin, same:
search_fields = ("name", "sku", "barcode")