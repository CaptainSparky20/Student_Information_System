import re
from django.urls import path, include, re_path
from django.views.generic import RedirectView
from django.views.static import serve as static_serve
from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.conf import settings
from django.http import Http404


def _serve_media(request, path):
    if not (settings.DEBUG or getattr(settings, "SERVE_MEDIA", False)):
        raise Http404
    return static_serve(request, path, document_root=settings.MEDIA_ROOT)


urlpatterns = [
    path('admin/', admin.site.urls),

    path('', RedirectView.as_view(pattern_name='accounts:login', permanent=False)),

    path('accounts/', include('accounts.urls', namespace='accounts')),
    path('student/', include('student.urls', namespace='student')),
    path('lecturer/', include('lecturer.urls', namespace='lecturer')),
    path('adminportal/', include('adminportal.urls')),
    path('dashboard/', include('dashboard.urls', namespace='dashboard')),
    path('notifications/', include('notifications.urls', namespace='notifications')),
    path('logout/', auth_views.LogoutView.as_view(next_page='accounts:login'), name='logout'),
    path('accounts/', include('django.contrib.auth.urls')),
]

if settings.DEBUG or getattr(settings, "SERVE_MEDIA", False):
    media_prefix = settings.MEDIA_URL.lstrip("/")
    if media_prefix:
        urlpatterns += [
            re_path(rf"^{re.escape(media_prefix)}(?P<path>.*)$", _serve_media, name="serve_media"),
        ]
