"""URL configuration for RetailVision AI."""

from django.contrib import admin
from django.urls import path, include
from django.views.generic import TemplateView
from django.conf import settings
from django.conf.urls.static import static

from core.views import (
    landing, signup, user_login, user_logout,
    store_switch, store_list,
)

urlpatterns = [
    path('admin/', admin.site.urls),

    # Landing + auth
    path('', landing, name='landing'),
    path('signup/', signup, name='signup'),
    path('login/', user_login, name='login'),
    path('logout/', user_logout, name='logout'),

    # Store management
    path('stores/', store_list, name='store_list'),
    path('stores/<int:store_id>/switch/', store_switch, name='store_switch'),

    # Modules
    path('dashboard/', include('dashboard.urls')),
    path('analytics/', include('analytics.urls')),
    path('assistant/', include('assistant.urls')),
    path('alerts/', include('alerts.urls')),
    path('forecast/', include('forecast.urls')),
    path('edge/', include('edge.urls')),
    path('api/', include('api.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
    urlpatterns += static(settings.STATIC_URL, document_root=settings.STATIC_ROOT)
