"""delivery/admin.py"""

from django.contrib import admin

from .models import (
    DeliveryTrip, DeliveryTripItem, Driver, FuelLog, MaintenanceLog, Vehicle, VehicleLocationLog,
)


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ("registration_number", "vehicle_type", "status", "capacity_kg", "insurance_expiry_date", "next_service_due")
    list_filter = ("status", "vehicle_type", "fuel_type")
    search_fields = ("registration_number",)


@admin.register(Driver)
class DriverAdmin(admin.ModelAdmin):
    list_display = ("employee", "license_number", "license_expiry_date", "assigned_vehicle")
    list_filter = ("assigned_vehicle",)
    search_fields = ("employee__full_name", "license_number")
    autocomplete_fields = ("employee", "assigned_vehicle")


class DeliveryTripItemInline(admin.TabularInline):
    model = DeliveryTripItem
    extra = 1
    autocomplete_fields = ("dispatch_order",)


@admin.register(DeliveryTrip)
class DeliveryTripAdmin(admin.ModelAdmin):
    list_display = ("id", "vehicle", "driver", "trip_date", "status", "distance_km")
    list_filter = ("status", "trip_date", "vehicle")
    search_fields = ("route_area",)
    autocomplete_fields = ("vehicle", "driver")
    inlines = [DeliveryTripItemInline]

    @admin.display(description="Distance (km)")
    def distance_km(self, obj):
        return obj.distance_km if obj.distance_km is not None else "—"


@admin.register(DeliveryTripItem)
class DeliveryTripItemAdmin(admin.ModelAdmin):
    list_display = ("trip", "dispatch_order", "delivery_status", "delivery_address", "delivered_at")
    list_filter = ("delivery_status", "trip__trip_date")
    search_fields = ("delivery_address", "customer_contact")
    autocomplete_fields = ("trip", "dispatch_order")


@admin.register(VehicleLocationLog)
class VehicleLocationLogAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "latitude", "longitude", "speed_kmh", "timestamp")
    list_filter = ("vehicle",)
    date_hierarchy = "timestamp"

    def has_add_permission(self, request):
        return False  # created only via the API endpoint, not manually

    def has_change_permission(self, request, obj=None):
        return False


@admin.register(FuelLog)
class FuelLogAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "date", "liters", "cost", "odometer_reading")
    list_filter = ("vehicle", "date")
    autocomplete_fields = ("vehicle",)


@admin.register(MaintenanceLog)
class MaintenanceLogAdmin(admin.ModelAdmin):
    list_display = ("vehicle", "date", "description", "cost", "next_service_due")
    list_filter = ("vehicle", "date")
    autocomplete_fields = ("vehicle",)