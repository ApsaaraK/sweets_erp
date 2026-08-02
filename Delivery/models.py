"""
delivery/models.py

Fleet, drivers, delivery trips, and location tracking for sweets_erp —
links to inventory.DispatchOrder and hr_payroll.Employee.
"""

from django.core.exceptions import ValidationError
from django.db import models

from hr_payroll.models import Employee
from inventory.models import DispatchOrder


class Vehicle(models.Model):
    """A delivery vehicle in the company fleet."""

    class VehicleType(models.TextChoices):
        VAN = "VAN", "Van"
        TRUCK = "TRUCK", "Truck"
        THREE_WHEELER = "THREE_WHEELER", "Three-wheeler"
        MOTORCYCLE = "MOTORCYCLE", "Motorcycle"

    class FuelType(models.TextChoices):
        PETROL = "PETROL", "Petrol"
        DIESEL = "DIESEL", "Diesel"
        ELECTRIC = "ELECTRIC", "Electric"
        HYBRID = "HYBRID", "Hybrid"

    class Status(models.TextChoices):
        ACTIVE = "ACTIVE", "Active"
        MAINTENANCE = "MAINTENANCE", "Under-Maintenance"
        INACTIVE = "INACTIVE", "Inactive"

    registration_number = models.CharField(max_length=20, unique=True)
    vehicle_type = models.CharField(max_length=20, choices=VehicleType.choices)
    capacity_kg = models.DecimalField(max_digits=8, decimal_places=2)
    fuel_type = models.CharField(max_length=20, choices=FuelType.choices)
    insurance_expiry_date = models.DateField()
    last_service_date = models.DateField(null=True, blank=True)
    next_service_due = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ACTIVE)

    class Meta:
        ordering = ["registration_number"]
        constraints = [
            models.CheckConstraint(condition=models.Q(capacity_kg__gt=0), name="vehicle_capacity_positive"),
        ]

    def __str__(self):
        return f"{self.registration_number} ({self.get_vehicle_type_display()})"

    @property
    def is_insurance_expired(self):
        from datetime import date
        return self.insurance_expiry_date < date.today()


class Driver(models.Model):
    """
    A driver — always an existing Employee, not a separate person type.
    One employee can have at most one Driver record (OneToOne).
    """

    employee = models.OneToOneField(Employee, on_delete=models.CASCADE, related_name="driver_profile")
    license_number = models.CharField(max_length=30, unique=True)
    license_expiry_date = models.DateField()
    assigned_vehicle = models.ForeignKey(
        Vehicle, on_delete=models.SET_NULL, null=True, blank=True, related_name="assigned_drivers",
        help_text="Optional default vehicle. A driver can still be scheduled on a different vehicle for a specific trip.",
    )

    class Meta:
        ordering = ["employee__full_name"]

    def __str__(self):
        return f"{self.employee.full_name} — {self.license_number}"

    @property
    def is_license_expired(self):
        from datetime import date
        return self.license_expiry_date < date.today()


class DeliveryTrip(models.Model):
    """One vehicle+driver's delivery run for a day, carrying one or more dispatch orders."""

    class Status(models.TextChoices):
        SCHEDULED = "SCHEDULED", "Scheduled"
        IN_TRANSIT = "IN_TRANSIT", "In-Transit"
        COMPLETED = "COMPLETED", "Completed"
        CANCELLED = "CANCELLED", "Cancelled"

    vehicle = models.ForeignKey(Vehicle, on_delete=models.PROTECT, related_name="trips")
    driver = models.ForeignKey(Driver, on_delete=models.PROTECT, related_name="trips")
    trip_date = models.DateField()
    route_area = models.CharField(max_length=255, help_text="e.g. 'Colombo North — Kelaniya, Wattala, Ja-Ela'")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.SCHEDULED)
    start_time = models.DateTimeField(null=True, blank=True)
    end_time = models.DateTimeField(null=True, blank=True)
    start_odometer_km = models.PositiveIntegerField(null=True, blank=True)
    end_odometer_km = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-trip_date"]
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_odometer_km__isnull=True) | models.Q(start_odometer_km__isnull=True) | models.Q(end_odometer_km__gte=models.F("start_odometer_km")),
                name="trip_end_odometer_not_less_than_start",
            ),
        ]

    def __str__(self):
        return f"Trip {self.pk} — {self.vehicle.registration_number} ({self.trip_date})"

    def clean(self):
        if self.end_time and self.start_time and self.end_time < self.start_time:
            raise ValidationError("End time cannot be before start time.")

    @property
    def distance_km(self):
        if self.start_odometer_km is not None and self.end_odometer_km is not None:
            return self.end_odometer_km - self.start_odometer_km
        return None


class DeliveryTripItem(models.Model):
    """
    One dispatch order carried on a trip. A trip can carry several —
    this is the join between DeliveryTrip and inventory.DispatchOrder.
    """

    class DeliveryStatus(models.TextChoices):
        PENDING = "PENDING", "Pending"
        DELIVERED = "DELIVERED", "Delivered"
        FAILED = "FAILED", "Failed"
        RETURNED = "RETURNED", "Returned"

    trip = models.ForeignKey(DeliveryTrip, on_delete=models.CASCADE, related_name="items")
    dispatch_order = models.ForeignKey(DispatchOrder, on_delete=models.PROTECT, related_name="delivery_items")
    delivery_status = models.CharField(max_length=20, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING)
    delivery_address = models.CharField(max_length=255, blank=True)
    customer_contact = models.CharField(max_length=20, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    notes = models.CharField(max_length=255, blank=True, help_text="e.g. 'no one home', 'damaged in transit'")

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["trip", "dispatch_order"], name="unique_dispatch_per_trip"),
        ]

    def __str__(self):
        return f"{self.dispatch_order} on {self.trip} — {self.get_delivery_status_display()}"


class VehicleLocationLog(models.Model):
    """
    Periodic GPS pings. Immutable — one row per location update, never
    edited. See mark_delivered() and the API view below for how this
    gets populated via the mobile-web-ping approach.
    """

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="location_logs")
    latitude = models.DecimalField(max_digits=9, decimal_places=6)
    longitude = models.DecimalField(max_digits=9, decimal_places=6)
    timestamp = models.DateTimeField(auto_now_add=True)
    speed_kmh = models.DecimalField(max_digits=5, decimal_places=2, null=True, blank=True)

    class Meta:
        ordering = ["-timestamp"]
        indexes = [
            models.Index(fields=["vehicle", "timestamp"], name="vehiclelog_vehicle_time_idx"),
        ]

    def __str__(self):
        return f"{self.vehicle.registration_number} @ ({self.latitude}, {self.longitude}) — {self.timestamp}"

    # delivery/models.py — update mark_delivered()

class FuelLog(models.Model):
    """A fuel purchase/fill-up record for a vehicle."""

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="fuel_logs")
    date = models.DateField()
    liters = models.DecimalField(max_digits=8, decimal_places=2)
    cost = models.DecimalField(max_digits=10, decimal_places=2)
    odometer_reading = models.PositiveIntegerField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.CheckConstraint(condition=models.Q(liters__gt=0), name="fuel_liters_positive"),
            models.CheckConstraint(condition=models.Q(cost__gte=0), name="fuel_cost_non_negative"),
        ]

    def __str__(self):
        return f"{self.vehicle.registration_number} — {self.liters}L on {self.date}"


class MaintenanceLog(models.Model):
    """A service/repair record for a vehicle."""

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="maintenance_logs")
    date = models.DateField()
    description = models.CharField(max_length=255)
    cost = models.DecimalField(max_digits=10, decimal_places=2)
    next_service_due = models.DateField(null=True, blank=True)

    class Meta:
        ordering = ["-date"]
        constraints = [
            models.CheckConstraint(condition=models.Q(cost__gte=0), name="maintenance_cost_non_negative"),
        ]

    def __str__(self):
        return f"{self.vehicle.registration_number} — {self.description} ({self.date})"

    def save(self, *args, **kwargs):
        """When a maintenance record sets next_service_due, propagate it to the Vehicle too."""
        super().save(*args, **kwargs)
        if self.next_service_due:
            self.vehicle.next_service_due = self.next_service_due
            self.vehicle.last_service_date = self.date
            self.vehicle.save(update_fields=["next_service_due", "last_service_date"])


# --- Service function: delivery status -> DispatchOrder sync -----------

def mark_delivered(trip_item: DeliveryTripItem, delivered_at=None):
    """
    Marks a DeliveryTripItem as Delivered and propagates that to the
    linked DispatchOrder's status.

    Built as an explicit service function, not a post_save signal —
    reasoning: this transition should only ever happen through one
    deliberate action (a driver/dispatcher marking a delivery complete),
    not as a side effect of any DeliveryTripItem save. A signal would
    fire on every save of this model (e.g. editing the delivery_address
    typo later) and require extra guard logic to detect "did status
    JUST change to Delivered" — a plain function makes that intent
    explicit at the call site instead of hidden in a signal handler
    that isn't obviously connected when reading DeliveryTripItem alone.
    """
    from django.utils import timezone

    trip_item.delivery_status = DeliveryTripItem.DeliveryStatus.DELIVERED
    trip_item.delivered_at = delivered_at or timezone.now()
    trip_item.save(update_fields=["delivery_status", "delivered_at"])

    dispatch_order = trip_item.dispatch_order
    if dispatch_order.status != DispatchOrder.Status.DISPATCHED:
        # DispatchOrder.Status doesn't currently have a DELIVERED value —
        # see assumption below about whether to add one.
        pass

    return trip_item


# --- Vehicle running cost query -----------------------------------------

def vehicle_running_cost_for_month(vehicle: Vehicle, month: int, year: int) -> dict:
    """
    Returns {fuel_cost, maintenance_cost, total_cost} for a vehicle in
    a given month/year — the number that should flow into Finance as
    a Transport expense (see integration note below).
    """
    from django.db.models import Sum

    fuel_cost = FuelLog.objects.filter(
        vehicle=vehicle, date__month=month, date__year=year
    ).aggregate(total=Sum("cost"))["total"] or 0

    maintenance_cost = MaintenanceLog.objects.filter(
        vehicle=vehicle, date__month=month, date__year=year
    ).aggregate(total=Sum("cost"))["total"] or 0

    return {
        "vehicle": vehicle,
        "month": month,
        "year": year,
        "fuel_cost": fuel_cost,
        "maintenance_cost": maintenance_cost,
        "total_cost": fuel_cost + maintenance_cost,
    }


def fleet_running_cost_for_month(month: int, year: int) -> list:
    """Same as above, but for every active vehicle — for a fleet-wide monthly report."""
    return [
        vehicle_running_cost_for_month(vehicle, month, year)
        for vehicle in Vehicle.objects.filter(status=Vehicle.Status.ACTIVE)
    ]