from django.urls import path
from . import views

app_name = 'forecast'

urlpatterns = [
    path('', views.forecast_view, name='forecast'),
    path('refresh/', views.refresh, name='refresh'),
]
