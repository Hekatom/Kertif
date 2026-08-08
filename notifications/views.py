# notifications/views.py
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from django.utils.translation import gettext
from django.views.decorators.http import require_POST

from .models import Notification
from profiles.decorators import issuer_active_required


@login_required
@issuer_active_required
def issuer_notification_list(request):
    notifications = Notification.objects.filter(
        user=request.user
    ).select_related('related_certificate', 'related_relink_request')

    unread_count = notifications.filter(is_read=False).count()

    # Auto-mark as read when viewing the list
    notifications.filter(is_read=False).update(is_read=True, read_at=timezone.now())

    context = {
        'page_title': gettext('Notifications'),
        'notifications': notifications,
        'unread_count': unread_count,
        'view_role': 'issuer',
    }
    return render(request, 'notifications/issuer_notifications.html', context)


@login_required
def recipient_notification_list(request):
    notifications = Notification.objects.filter(
        user=request.user
    ).select_related('related_certificate', 'related_relink_request')

    unread_count = notifications.filter(is_read=False).count()

    notifications.filter(is_read=False).update(is_read=True, read_at=timezone.now())

    context = {
        'page_title': gettext('Notifications'),
        'notifications': notifications,
        'unread_count': unread_count,
        'view_role': 'recipient',
    }
    return render(request, 'notifications/recipient_notifications.html', context)


@login_required
@require_POST
def notification_mark_read(request, notification_id):
    n = get_object_or_404(Notification, id=notification_id, user=request.user)
    n.mark_as_read()
    return JsonResponse({'success': True})


@login_required
@require_POST
def notification_mark_all_read(request):
    Notification.objects.filter(user=request.user, is_read=False).update(
        is_read=True, read_at=timezone.now()
    )
    return JsonResponse({'success': True})
