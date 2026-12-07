from django.urls import path
from . import views

app_name = 'alerts'

urlpatterns = [
    path('', views.list_alerts, name='list'),
    path('<int:event_id>/ack/', views.ack, name='ack'),
    path('<int:event_id>/resolve/', views.resolve, name='resolve'),
    path('run/', views.run_engine, name='run'),
]
