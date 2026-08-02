# delivery/views.py — add this

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import render, redirect

from accounts.decorators import role_required
from accounts.models import User
from .models import DeliveryTrip, Driver, IssueReport, Vehicle


@role_required(User.Role.DELIVERY, User.Role.ADMIN, User.Role.SUPERVISOR)
def my_trips(request):
    """
    Delivery role sees only trips where they're the assigned driver.
    Admin/Supervisor see everything — no filtering for those roles.
    """
    if request.user.role == User.Role.DELIVERY:
        driver = Driver.objects.filter(employee__user=request.user).first()
        trips = DeliveryTrip.objects.filter(driver=driver) if driver else DeliveryTrip.objects.none()
    else:
        trips = DeliveryTrip.objects.all()

    return render(request, "delivery/my_trips.html", {"trips": trips.select_related("vehicle", "driver")})
# delivery/views.py — add this, with correct imports already available in this file


@login_required
def report_issue(request):
    if request.method == "POST":
        vehicle = Vehicle.objects.filter(pk=request.POST.get("vehicle_id")).first()
        if not vehicle:
            messages.error(request, "Select a vehicle.")
            return redirect("delivery:report_issue")
        IssueReport.objects.create(
            vehicle=vehicle, issue_type=request.POST.get("issue_type"),
            description=request.POST.get("description", ""), reported_by=request.user,
        )
        messages.success(request, "Issue reported.")
        return redirect("delivery:report_issue")

    return render(request, "delivery/report_issue.html", {"vehicles": Vehicle.objects.filter(status="ACTIVE")})