from profiles.models import IssuerProfile, RecipientProfile


def _unread_notifications_count(user):
    try:
        from notifications.models import Notification
        return Notification.objects.filter(user=user, is_read=False).count()
    except Exception:
        return 0


def issuer_context(request):
    issuer = None
    is_active = False
    unread_notifications = 0
    if request.user.is_authenticated:
        issuer = getattr(request.user, "issuer_profile", None)
        if issuer:
            is_active = issuer.is_active
        unread_notifications = _unread_notifications_count(request.user)
    return {
        "issuer": issuer,
        "issuer_is_active": is_active,
        "unread_notifications_count": unread_notifications,
    }


def recipient_context(request):
    recipient = None
    unread_notifications = 0
    if request.user.is_authenticated:
        recipient = getattr(request.user, "recipient_profile", None)
        unread_notifications = _unread_notifications_count(request.user)
    return {
        "recipient": recipient,
        "unread_notifications_count": unread_notifications,
    }