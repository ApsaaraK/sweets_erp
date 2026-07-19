"""
delivery/api_views.py

DRF endpoint the driver's phone browser POSTs to periodically. Requires
authentication — the driver logs in via their normal accounts.User
session on their phone browser once, then the tracking page's JS calls
this endpoint silently in the background.
"""

from rest_framework import status
from rest_framework.decorators import api_view, permission_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response

from .models import Driver, VehicleLocationLog


@api_view(["POST"])
@permission_classes([IsAuthenticated])
def log_location(request):
    """
    Expects JSON: {"latitude": 6.9271, "longitude": 79.8612, "speed_kmh": 34.2}
    speed_kmh is optional — the browser Geolocation API often doesn't
    provide it reliably, especially at low speeds or on older devices.

    Resolves the vehicle from the logged-in driver's assigned_vehicle,
    OR from their currently IN_TRANSIT trip if they're on a different
    vehicle than their default assignment.
    """
    try:
        driver = Driver.objects.get(employee__user=request.user)
    except Driver.DoesNotExist:
        return Response({"error": "This account is not linked to a driver profile."}, status=status.HTTP_403_FORBIDDEN)

    active_trip = driver.trips.filter(status="IN_TRANSIT").order_by("-trip_date").first()
    vehicle = active_trip.vehicle if active_trip else driver.assigned_vehicle

    if vehicle is None:
        return Response({"error": "No active trip or assigned vehicle found for this driver."}, status=status.HTTP_400_BAD_REQUEST)

    latitude = request.data.get("latitude")
    longitude = request.data.get("longitude")
    speed_kmh = request.data.get("speed_kmh")

    if latitude is None or longitude is None:
        return Response({"error": "latitude and longitude are required."}, status=status.HTTP_400_BAD_REQUEST)

    log = VehicleLocationLog.objects.create(
        vehicle=vehicle, latitude=latitude, longitude=longitude, speed_kmh=speed_kmh,
    )

    return Response({"status": "logged", "vehicle": vehicle.registration_number, "timestamp": log.timestamp}, status=status.HTTP_201_CREATED)