from django.urls import path
from . import views

app_name = "notifications"

urlpatterns = [
    path("bell/", views.bell_dropdown, name="bell_dropdown"),
    path("mark-read/<int:pk>/", views.mark_read, name="mark_read"),
    path("mark-all-read/", views.mark_all_read, name="mark_all_read"),
    path("log/", views.notification_log, name="log"),
    path("preferences/", views.preferences, name="preferences"),
]