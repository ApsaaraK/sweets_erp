"""
delivery/models.py

Fleet, drivers, delivery trips, and location tracking for sweets_erp —
links to inventory.DispatchOrder and hr_payroll.Employee.
"""

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models, transaction

from hr_payroll.models import Employee
from inventory.models import DispatchOrder
from inventory.models import Product, Warehouse, dispatch_stock
from finance.models import ChartOfAccounts, Income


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
    edited.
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
    this transition should only ever happen through one deliberate
    action, not as a side effect of any DeliveryTripItem save.
    """
    from django.utils import timezone

    trip_item.delivery_status = DeliveryTripItem.DeliveryStatus.DELIVERED
    trip_item.delivered_at = delivered_at or timezone.now()
    trip_item.save(update_fields=["delivery_status", "delivered_at"])

    dispatch_order = trip_item.dispatch_order
    dispatch_order.status = DispatchOrder.Status.DELIVERED
    dispatch_order.save(update_fields=["status"])

    return trip_item


# --- Vehicle running cost query -----------------------------------------

def vehicle_running_cost_for_month(vehicle: Vehicle, month: int, year: int) -> dict:
    """
    Returns {fuel_cost, maintenance_cost, total_cost} for a vehicle in
    a given month/year.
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


class IssueReport(models.Model):
    """A driver/supervisor-submitted vehicle issue."""

    class IssueType(models.TextChoices):
        BREAKDOWN = "BREAKDOWN", "Breakdown"
        ACCIDENT = "ACCIDENT", "Accident"
        MECHANICAL = "MECHANICAL", "Mechanical Issue"
        OTHER = "OTHER", "Other"

    vehicle = models.ForeignKey(Vehicle, on_delete=models.CASCADE, related_name="issue_reports")
    issue_type = models.CharField(max_length=20, choices=IssueType.choices)
    description = models.TextField()
    reported_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    reported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-reported_at"]

    def __str__(self):
        return f"{self.vehicle.registration_number} — {self.get_issue_type_display()} ({self.reported_at})"

    def save(self, *args, **kwargs):
        is_new = self.pk is None
        super().save(*args, **kwargs)
        if is_new and self.issue_type == self.IssueType.BREAKDOWN:
            from notifications.services import create_notification
            create_notification(
                category="VEHICLE_BREAKDOWN", title=f"Breakdown: {self.vehicle.registration_number}",
                message=self.description[:200], source_object=self.vehicle, severity="CRITICAL",
            )
class VanCustomer(models.Model):
    """Lightweight quick-add customer for on-the-spot van sales."""

    name = models.CharField(max_length=150)
    phone = models.CharField(max_length=20, blank=True)
    address = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ["name"]

    def __str__(self):
        return self.name


class VanSaleOrder(models.Model):
    """One customer visit during a DeliveryTrip — groups one or more product lines."""

    class Status(models.TextChoices):
        DRAFT = "DRAFT", "Draft"
        CONFIRMED = "CONFIRMED", "Confirmed"
        CANCELLED = "CANCELLED", "Cancelled"

    trip = models.ForeignKey(DeliveryTrip, on_delete=models.PROTECT, related_name="van_sales")
    customer = models.ForeignKey(VanCustomer, on_delete=models.PROTECT, related_name="orders")
    warehouse = models.ForeignKey(Warehouse, on_delete=models.PROTECT, related_name="van_sales")
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.DRAFT)
    payment_status = models.CharField(max_length=20, choices=Income.PaymentStatus.choices, default=Income.PaymentStatus.PAID)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="van_sales_created")

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"VanSale#{self.pk} — {self.customer.name} ({self.get_status_display()})"

    @property
    def grand_total(self):
        return sum(item.line_total for item in self.items.all())


class VanSaleOrderItem(models.Model):
    """One product line on a VanSaleOrder."""

    order = models.ForeignKey(VanSaleOrder, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, related_name="van_sale_items")
    quantity = models.PositiveIntegerField()
    unit_price = models.DecimalField(max_digits=10, decimal_places=2)
    dispatch_order = models.ForeignKey(DispatchOrder, on_delete=models.PROTECT, null=True, blank=True, related_name="van_sale_items")
    income = models.ForeignKey(Income, on_delete=models.PROTECT, null=True, blank=True, related_name="van_sale_items")

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(unit_price__gte=0), name="vansale_item_price_non_negative"),
            models.CheckConstraint(condition=models.Q(quantity__gt=0), name="vansale_item_quantity_positive"),
            models.UniqueConstraint(fields=["order", "product"], name="unique_product_per_vansale"),
        ]

    def __str__(self):
        return f"{self.product.name} x {self.quantity}"

    @property
    def line_total(self):
        return self.quantity * self.unit_price


@transaction.atomic
def confirm_van_sale(order: VanSaleOrder):
    """
    Confirms a DRAFT VanSaleOrder: for each line item, creates a
    DispatchOrder and reuses inventory.dispatch_stock() to deduct
    FinishedGoodsStock, then creates a linked Income record.
    """
    if order.status != VanSaleOrder.Status.DRAFT:
        raise ValidationError(f"Only DRAFT orders can be confirmed (current: {order.get_status_display()}).")

    items = list(order.items.select_related("product"))
    if not items:
        raise ValidationError("Cannot confirm an order with no items.")

    income_account, _ = ChartOfAccounts.objects.get_or_create(
        account_name="Van/Route Sales", defaults={"account_type": ChartOfAccounts.AccountType.INCOME}
    )

    for item in items:
        dispatch = DispatchOrder.objects.create(
            product=item.product, quantity=item.quantity,
            destination=order.customer.name, warehouse=order.warehouse,
            created_by=order.created_by,
        )
        dispatch_stock(dispatch)

        income = Income.objects.create(
            account=income_account, customer_name=order.customer.name,
            product=item.product, quantity=item.quantity, unit_price=item.unit_price,
            date=order.created_at.date(), payment_status=order.payment_status,
            dispatch_order=dispatch,
        )

        item.dispatch_order = dispatch
        item.income = income
        item.save(update_fields=["dispatch_order", "income"])

@transaction.atomic
def confirm_van_sale(order: VanSaleOrder):
    """
    Confirms a DRAFT VanSaleOrder: for each line item, creates a
    DispatchOrder and reuses inventory.dispatch_stock() to deduct
    FinishedGoodsStock, then creates a linked Income record.

    NOTE: does NOT send the ORDER_PLACED notification itself — see
    confirm_van_sale_with_notification() below. Keeping notification
    creation outside this atomic block means a notification failure
    (e.g. a DB hiccup) can never roll back an already-completed sale.
    """
    if order.status != VanSaleOrder.Status.DRAFT:
        raise ValidationError(f"Only DRAFT orders can be confirmed (current: {order.get_status_display()}).")

    items = list(order.items.select_related("product"))
    if not items:
        raise ValidationError("Cannot confirm an order with no items.")

    income_account, _ = ChartOfAccounts.objects.get_or_create(
        account_name="Van/Route Sales", defaults={"account_type": ChartOfAccounts.AccountType.INCOME}
    )

    for item in items:
        dispatch = DispatchOrder.objects.create(
            product=item.product, quantity=item.quantity,
            destination=order.customer.name, warehouse=order.warehouse,
            created_by=order.created_by,
        )
        dispatch_stock(dispatch)

        income = Income.objects.create(
            account=income_account, customer_name=order.customer.name,
            product=item.product, quantity=item.quantity, unit_price=item.unit_price,
            date=order.created_at.date(), payment_status=order.payment_status,
            dispatch_order=dispatch,
        )

        item.dispatch_order = dispatch
        item.income = income
        item.save(update_fields=["dispatch_order", "income"])

    order.status = VanSaleOrder.Status.CONFIRMED
    order.save(update_fields=["status"])
    return order


def confirm_van_sale_with_notification(order: VanSaleOrder):
    """
    Wraps confirm_van_sale(): the sale itself is atomic and must succeed
    or fully roll back. The ORDER_PLACED notification is best-effort —
    if it fails, the sale still stands (already committed), and the
    failure is logged rather than silently swallowed or allowed to
    void a completed transaction.
    """
    order = confirm_van_sale(order)

    try:
        from notifications.services import create_notification
        create_notification(
            category="ORDER_PLACED", title=f"New order: {order.customer.name}",
            message=f"Order #{order.id} for Rs. {order.grand_total} — {order.items.count()} item(s), trip: {order.trip.route_area}.",
            source_object=order, severity="INFO",
        )
    except Exception:
        import logging
        logging.getLogger("notifications").exception(
            f"Failed to send ORDER_PLACED notification for VanSaleOrder {order.id}"
        )

    return order