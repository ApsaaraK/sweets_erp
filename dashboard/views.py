"""
dashboard/views.py

One dispatcher view (home) routes to a role-specific summary based on
request.user.role. Kept as summary numbers and short lists, no charts.
"""

from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from accounts.decorators import role_required
from accounts.models import User
from delivery.models import DeliveryTrip, Driver, Vehicle
from finance.models import Income
from finance.reports import profit_and_loss
from hr_payroll.models import Attendance, Employee, Leave, PayrollBatch
from inventory.models import ProductionBatch, get_low_stock_materials


@login_required
def home(request):
    role = request.user.role
    if request.user.is_superuser or role == User.Role.ADMIN:
        return admin_dashboard(request)
    if role == User.Role.HR:
        return hr_dashboard(request)
    if role == User.Role.INVENTORY:
        return inventory_dashboard(request)
    if role == User.Role.DELIVERY:
        return delivery_dashboard(request)
    if role == User.Role.FINANCE:
        return finance_dashboard(request)
    if role == User.Role.SUPERVISOR:
        return supervisor_dashboard(request)
    return render(request, "dashboard/home.html", {"role": "unknown"})


@role_required(User.Role.ADMIN)
def admin_dashboard(request):
    today = date.today()
    total_employees = Employee.objects.filter(is_active=True).count()
    current_batch = PayrollBatch.objects.filter(month=today.month, year=today.year).first()
    pnl = profit_and_loss(today.month, today.year)
    active_deliveries = DeliveryTrip.objects.filter(status=DeliveryTrip.Status.IN_TRANSIT).count()

    context = {
        "role": "Admin",
        "total_employees": total_employees,
        "monthly_payroll_cost": current_batch.total_company_cost if current_batch else None,
        "low_stock_count": get_low_stock_materials().count(),
        "active_deliveries": active_deliveries,
        "monthly_net_profit": pnl["net_profit"],
        "monthly_income": pnl["total_income"],
        "monthly_expenses": pnl["total_expenses"],
    }
    return render(request, "dashboard/home.html", context)


@role_required(User.Role.HR)
def hr_dashboard(request):
    today = date.today()
    attendance_today = Attendance.objects.filter(date=today)
    attendance_summary = {
        label: attendance_today.filter(status=code).count()
        for code, label in Attendance.Status.choices
    }
    pending_leaves = Leave.objects.filter(status=Leave.Status.PENDING).select_related("employee")

    context = {
        "role": "HR",
        "attendance_summary": attendance_summary,
        "pending_leaves": pending_leaves,
        "pending_leave_count": pending_leaves.count(),
    }
    return render(request, "dashboard/home.html", context)


@role_required(User.Role.INVENTORY)
def inventory_dashboard(request):
    today = date.today()
    low_stock = get_low_stock_materials()
    todays_batches = ProductionBatch.objects.filter(production_date=today).select_related("product")

    context = {
        "role": "Inventory",
        "low_stock_materials": low_stock,
        "low_stock_count": low_stock.count(),
        "todays_batches": todays_batches,
    }
    return render(request, "dashboard/home.html", context)


@role_required(User.Role.DELIVERY)
def delivery_dashboard(request):
    today = date.today()
    driver = Driver.objects.filter(employee__user=request.user).first()

    todays_trips = DeliveryTrip.objects.filter(trip_date=today)
    if driver:
        todays_trips = todays_trips.filter(driver=driver)
    todays_trips = todays_trips.select_related("vehicle")

    pending_deliveries = 0
    for trip in todays_trips:
        pending_deliveries += trip.items.filter(delivery_status="PENDING").count()

    vehicles_due_service = Vehicle.objects.filter(
        next_service_due__lte=today + timedelta(days=7), status=Vehicle.Status.ACTIVE
    )

    context = {
        "role": "Delivery",
        "todays_trips": todays_trips,
        "todays_trip_count": todays_trips.count(),
        "pending_deliveries": pending_deliveries,
        "vehicles_due_service": vehicles_due_service,
        "vehicles_due_service_count": vehicles_due_service.count(),
    }
    return render(request, "dashboard/home.html", context)


@role_required(User.Role.FINANCE)
def finance_dashboard(request):
    today = date.today()
    pnl = profit_and_loss(today.month, today.year)
    pending_payments = Income.objects.filter(
        payment_status__in=[Income.PaymentStatus.PENDING, Income.PaymentStatus.PARTIAL]
    ).select_related("product")

    context = {
        "role": "Finance",
        "monthly_income": pnl["total_income"],
        "monthly_expenses": pnl["total_expenses"],
        "monthly_net_profit": pnl["net_profit"],
        "pending_payments": pending_payments,
        "pending_payment_count": pending_payments.count(),
    }
    return render(request, "dashboard/home.html", context)


@role_required(User.Role.SUPERVISOR)
def supervisor_dashboard(request):
    today = date.today()
    todays_batches = ProductionBatch.objects.filter(production_date=today).select_related("product")
    attendance_today = Attendance.objects.filter(date=today)

    context = {
        "role": "Supervisor",
        "todays_batches": todays_batches,
        "attendance_present_count": attendance_today.filter(status=Attendance.Status.PRESENT).count(),
    }
    return render(request, "dashboard/home.html", context)
# dashboard/views.py — add this
from django.http import JsonResponse
from delivery.models import VanSaleOrder

@login_required
def check_new_orders(request):
    """Returns whether any VanSaleOrder was confirmed after the given timestamp."""
    since = request.GET.get("since")
    qs = VanSaleOrder.objects.filter(status=VanSaleOrder.Status.CONFIRMED)
    if since:
        from django.utils.dateparse import parse_datetime
        since_dt = parse_datetime(since)
        if since_dt:
            qs = qs.filter(created_at__gt=since_dt)
    return JsonResponse({"has_new": qs.exists(), "checked_at": timezone.now().isoformat()})