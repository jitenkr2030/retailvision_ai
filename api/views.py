"""DRF API views — scoped to the authenticated user's tenant."""

from rest_framework import viewsets, status
from rest_framework.decorators import api_view, action
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from django.db.models import Sum, Avg

from core.models import Store, Camera, Organization, SubscriptionPlan
from analytics.models import (
    FootfallDaily, FootfallHourly, ConversionDaily, ZoneDwell,
    ShelfEngagement, QueueSnapshot, StaffCoverage, DemographicSnapshot,
    HeatmapSnapshot, CategorySales,
)
from alerts.models import AlertRule, AlertEvent
from alerts.engine import evaluate_rules

from . import serializers


class TenantScopedMixin:
    """Filter queryset by the user's organization (tenant)."""

    def get_queryset(self):
        qs = super().get_queryset()
        org = self.request.user.organization
        if not org:
            return qs.none()
        return qs.filter(store__organization=org)


class StoreViewSet(viewsets.ModelViewSet):
    serializer_class = serializers.StoreSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        org = self.request.user.organization
        if not org:
            return Store.objects.none()
        return Store.objects.filter(organization=org)


class CameraViewSet(viewsets.ModelViewSet):
    serializer_class = serializers.CameraSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        org = self.request.user.organization
        if not org:
            return Camera.objects.none()
        return Camera.objects.filter(store__organization=org)


class FootfallDailyViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.FootfallDailySerializer
    queryset = FootfallDaily.objects.all()


class FootfallHourlyViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.FootfallHourlySerializer
    queryset = FootfallHourly.objects.all()


class ConversionDailyViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.ConversionDailySerializer
    queryset = ConversionDaily.objects.all()


class ZoneDwellViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.ZoneDwellSerializer
    queryset = ZoneDwell.objects.all()


class ShelfEngagementViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.ShelfEngagementSerializer
    queryset = ShelfEngagement.objects.all()


class QueueSnapshotViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.QueueSnapshotSerializer
    queryset = QueueSnapshot.objects.all()


class StaffCoverageViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.StaffCoverageSerializer
    queryset = StaffCoverage.objects.all()


class DemographicSnapshotViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.DemographicSnapshotSerializer
    queryset = DemographicSnapshot.objects.all()


class HeatmapSnapshotViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.HeatmapSnapshotSerializer
    queryset = HeatmapSnapshot.objects.all()


class AlertRuleViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.AlertRuleSerializer
    queryset = AlertRule.objects.all()


class AlertEventViewSet(TenantScopedMixin, viewsets.ReadOnlyModelViewSet):
    serializer_class = serializers.AlertEventSerializer
    queryset = AlertEvent.objects.all()


@api_view(['GET'])
def overview(request, store_id):
    """Aggregated KPI bundle for a store."""
    org = request.user.organization
    store = Store.objects.filter(id=store_id, organization=org).first()
    if not store:
        return Response({'detail': 'Store not found'}, status=404)

    foot = FootfallDaily.objects.filter(store=store).order_by('-date').first()
    conv = ConversionDaily.objects.filter(store=store).order_by('-date').first()
    cameras = Camera.objects.filter(store=store)
    return Response({
        'store': serializers.StoreSerializer(store).data,
        'footfall_today': serializers.FootfallDailySerializer(foot).data if foot else None,
        'conversion_today': serializers.ConversionDailySerializer(conv).data if conv else None,
        'cameras_online': sum(1 for c in cameras if c.status == 'online'),
        'cameras_total': cameras.count(),
        'open_alerts': AlertEvent.objects.filter(store=store, status='open').count(),
    })


@api_view(['POST'])
def run_alerts(request, store_id):
    """Trigger the alert rules engine for a store."""
    org = request.user.organization
    store = Store.objects.filter(id=store_id, organization=org).first()
    if not store:
        return Response({'detail': 'Store not found'}, status=404)
    fired = evaluate_rules(store)
    return Response({'fired': len(fired), 'events': serializers.AlertEventSerializer(fired, many=True).data})
