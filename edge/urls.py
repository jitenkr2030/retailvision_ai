"""Edge app URL config — live camera view + journey analytics page."""

from django.urls import path
from . import views

app_name = 'edge'

urlpatterns = [
    path('cameras/<int:camera_id>/live/', views.live_camera, name='live_camera'),
    path('cameras/<int:camera_id>/proxy/', views.live_proxy, name='live_proxy'),
    path('devices/', views.edge_devices, name='edge_devices'),
    path('journeys/', views.journeys, name='journeys'),
    path('webhooks/', views.webhooks, name='webhooks'),
]
