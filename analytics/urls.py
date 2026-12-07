"""Analytics URL config — one path per module."""

from django.urls import path
from . import views

app_name = 'analytics'

urlpatterns = [
    path('footfall/', views.footfall, name='footfall'),
    path('movement/', views.movement, name='movement'),
    path('heatmap/', views.heatmap, name='heatmap'),
    path('shelf/', views.shelf, name='shelf'),
    path('conversion/', views.conversion, name='conversion'),
    path('queue/', views.queue, name='queue'),
    path('staff/', views.staff, name='staff'),
    path('demographics/', views.demographics, name='demographics'),
    path('cameras/', views.cameras, name='cameras'),
]
