# notifications/views.py

from django.contrib import messages
from django.shortcuts import render, get_object_or_404, redirect
from django.contrib.auth.decorators import login_required
from django.views.decorators.http import require_POST
from core.utils import paginate_queryset
from .models import Notification

@login_required
def notification_list(request):
    # Get all notifications for the current user, ordered by creation time (newest first)
    notifications = request.user.notifications.order_by('-created_at', '-id')
    page_obj = paginate_queryset(request, notifications)
    return render(request, 'notification/list.html', {
        'notifications': page_obj,
        'page_obj': page_obj,
    })

@login_required
def mark_notification_as_read(request, pk):
    """
    Marks a specific notification as read.
    """
    notification = get_object_or_404(Notification, pk=pk, recipient=request.user)
    if request.method == 'POST':
        notification.is_read = True
        notification.save(update_fields=['is_read'])
        return redirect('notifications:list')
    return render(request, 'notification/confirm_mark_as_read.html', {'notification': notification})


@require_POST
@login_required
def mark_all_notifications_as_read(request):
    updated = request.user.notifications.filter(is_read=False).update(is_read=True)
    if updated:
        messages.success(request, f"Marked {updated} notification{'s' if updated != 1 else ''} as read.")
    return redirect('notifications:list')
