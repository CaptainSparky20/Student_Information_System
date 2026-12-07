from .models import Notification


def unread_notifications(request):
    """Expose unread notification count for authenticated users across templates."""
    user = getattr(request, "user", None)
    if user and user.is_authenticated:
        return {
            "unread_notifications_count": Notification.objects.filter(
                recipient=user,
                is_read=False,
            ).count()
        }
    return {"unread_notifications_count": 0}
