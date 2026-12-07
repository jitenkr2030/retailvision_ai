"""API URL config — REST endpoints for the platform."""

from django.urls import path, include
from rest_framework.routers import DefaultRouter
from rest_framework.authtoken.views import obtain_auth_token

from . import views
from edge.ingest_views import ingest_events, ingest_heartbeat, ingest_journey

router = DefaultRouter()
router.register('stores', views.StoreViewSet, basename='store')
router.register('cameras', views.CameraViewSet, basename='camera')
router.register('footfall/daily', views.FootfallDailyViewSet)
router.register('footfall/hourly', views.FootfallHourlyViewSet)
router.register('conversion', views.ConversionDailyViewSet)
router.register('zones', views.ZoneDwellViewSet)
router.register('shelf', views.ShelfEngagementViewSet)
router.register('queue', views.QueueSnapshotViewSet)
router.register('staff', views.StaffCoverageViewSet)
router.register('demographics', views.DemographicSnapshotViewSet)
router.register('heatmaps', views.HeatmapSnapshotViewSet)
router.register('alerts/rules', views.AlertRuleViewSet)
router.register('alerts/events', views.AlertEventViewSet)

urlpatterns = [
    path('', include(router.urls)),
    path('auth-token/', obtain_auth_token),
    path('overview/<int:store_id>/', views.overview, name='api_overview'),
    path('alerts/run/<int:store_id>/', views.run_alerts, name='api_run_alerts'),
    # Edge device ingestion (API-key auth)
    path('ingest/events/', ingest_events, name='api_ingest_events'),
    path('ingest/heartbeat/', ingest_heartbeat, name='api_ingest_heartbeat'),
    path('ingest/journey/', ingest_journey, name='api_ingest_journey'),
]
