from django.urls import path
from .views import (
    unified_dashboard,
    profile_view,
    profile_update,
    parent_update,
    announcement_list,
    announcement_create,
    announcement_delete,
)

app_name = "dashboard"

urlpatterns = [
    path('', unified_dashboard, name='main_dashboard'),
    path('profile/', profile_view, name='profile'),
    path('profile/update/', profile_update, name='profile_update'),
    path("guardian/<int:pk>/update/", parent_update, name="parent_update"),
    path("announcements/", announcement_list, name="announcements"),
    path("announcements/new/", announcement_create, name="announcement_create"),
    path("announcements/<int:pk>/delete/", announcement_delete, name="announcement_delete"),
]
