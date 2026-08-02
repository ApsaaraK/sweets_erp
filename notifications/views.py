from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .defaults import ROLE_CATEGORY_DEFAULTS
from .models import Notification, NotificationCategory, NotificationPreference


@login_required
def bell_dropdown(request):
    notifications = Notification.objects.filter(recipient=request.user)[:10]
    unread_count = Notification.objects.filter(recipient=request.user, is_read=False).count()
    return JsonResponse({
        "unread_count": unread_count,
        "notifications": [
            {"id": n.id, "title": n.title, "message": n.message, "severity": n.severity,
             "is_read": n.is_read, "created_at": n.created_at.strftime("%b %d, %H:%M")}
            for n in notifications
        ],
    })


@login_required
@require_POST
def mark_read(request, pk):
    notif = get_object_or_404(Notification, pk=pk, recipient=request.user)
    notif.is_read = True
    notif.save(update_fields=["is_read"])
    return JsonResponse({"status": "ok"})


@login_required
@require_POST
def mark_all_read(request):
    Notification.objects.filter(recipient=request.user, is_read=False).update(is_read=True)
    return JsonResponse({"status": "ok"})


@login_required
def notification_log(request):
    notifications = Notification.objects.filter(recipient=request.user)
    category = request.GET.get("category")
    severity = request.GET.get("severity")
    read_status = request.GET.get("read")
    if category:
        notifications = notifications.filter(category=category)
    if severity:
        notifications = notifications.filter(severity=severity)
    if read_status == "unread":
        notifications = notifications.filter(is_read=False)
    elif read_status == "read":
        notifications = notifications.filter(is_read=True)

    return render(request, "notifications/log.html", {"notifications": notifications, "categories": NotificationCategory.choices})


@login_required
def preferences(request):
    if request.method == "POST":
        for category, _ in NotificationCategory.choices:
            is_enabled = request.POST.get(f"pref_{category}") == "on"
            NotificationPreference.objects.update_or_create(
                user=request.user, category=category, defaults={"is_enabled": is_enabled}
            )
        return redirect("notifications:preferences")

    existing_prefs = {p.category: p.is_enabled for p in NotificationPreference.objects.filter(user=request.user)}
    role_defaults = ROLE_CATEGORY_DEFAULTS.get(request.user.role, [])
    rows = [
        {"category": cat, "label": label, "enabled": existing_prefs.get(cat, cat in role_defaults)}
        for cat, label in NotificationCategory.choices
    ]
    return render(request, "notifications/preferences.html", {"rows": rows})