"""Dashboard URL config."""

from django.urls import path
from . import views
from .extra_views import (
    multi_store, reports, export_footfall, export_conversion,
    export_shelf, export_categories, export_zones,
)

app_name = 'dashboard'

urlpatterns = [
    path('', views.home, name='home'),
    path('multi-store/', multi_store, name='multi_store'),
    path('reports/', reports, name='reports'),
    path('reports/export/footfall/', export_footfall, name='export_footfall'),
    path('reports/export/conversion/', export_conversion, name='export_conversion'),
    path('reports/export/shelf/', export_shelf, name='export_shelf'),
    path('reports/export/categories/', export_categories, name='export_categories'),
    path('reports/export/zones/', export_zones, name='export_zones'),
]
