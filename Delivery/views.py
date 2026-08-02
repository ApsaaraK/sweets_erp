# delivery/views.py — add this

from django.contrib.auth.decorators import login_required
from django.shortcuts import render

from accounts.decorators import role_required
from accounts.models import User
from .models import DeliveryTrip, Driver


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