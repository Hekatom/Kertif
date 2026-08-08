# notifications/utils.py


def create_notification(user, notification_type, title, message,
                        related_certificate=None, related_relink_request=None):
    """Creates a Notification record for the given user.
    Wrapped in try/except so that a notification failure never blocks the main flow.
    """
    try:
        from notifications.models import Notification
        Notification.objects.create(
            user=user,
            notification_type=notification_type,
            title=title,
            message=message,
            related_certificate=related_certificate,
            related_relink_request=related_relink_request,
        )
    except Exception:
        pass
