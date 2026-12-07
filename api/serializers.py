"""DRF serializers for the API."""

from rest_framework import serializers
from core.models import Organization, Store, Camera, SubscriptionPlan, User
from analytics.models import (
    FootfallDaily, FootfallHourly, ConversionDaily, ZoneDwell,
    ShelfEngagement, QueueSnapshot, StaffCoverage, DemographicSnapshot,
    HeatmapSnapshot,
)
from alerts.models import AlertRule, AlertEvent


class SubscriptionPlanSerializer(serializers.ModelSerializer):
    class Meta:
        model = SubscriptionPlan
        fields = '__all__'


class OrganizationSerializer(serializers.ModelSerializer):
    subscription_plan = SubscriptionPlanSerializer(read_only=True)
    class Meta:
        model = Organization
        fields = ['id', 'name', 'slug', 'industry', 'subscription_plan', 'subscription_status', 'is_active']


class StoreSerializer(serializers.ModelSerializer):
    class Meta:
        model = Store
        fields = ['id', 'name', 'code', 'city', 'state', 'is_active', 'opening_time', 'closing_time', 'area_sqft', 'zones']


class CameraSerializer(serializers.ModelSerializer):
    class Meta:
        model = Camera
        fields = '__all__'


class FootfallDailySerializer(serializers.ModelSerializer):
    class Meta:
        model = FootfallDaily
        fields = '__all__'


class FootfallHourlySerializer(serializers.ModelSerializer):
    class Meta:
        model = FootfallHourly
        fields = '__all__'


class ConversionDailySerializer(serializers.ModelSerializer):
    class Meta:
        model = ConversionDaily
        fields = '__all__'


class ZoneDwellSerializer(serializers.ModelSerializer):
    class Meta:
        model = ZoneDwell
        fields = '__all__'


class ShelfEngagementSerializer(serializers.ModelSerializer):
    class Meta:
        model = ShelfEngagement
        fields = '__all__'


class QueueSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = QueueSnapshot
        fields = '__all__'


class StaffCoverageSerializer(serializers.ModelSerializer):
    class Meta:
        model = StaffCoverage
        fields = '__all__'


class DemographicSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = DemographicSnapshot
        fields = '__all__'


class HeatmapSnapshotSerializer(serializers.ModelSerializer):
    class Meta:
        model = HeatmapSnapshot
        fields = '__all__'


class AlertRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = AlertRule
        fields = '__all__'


class AlertEventSerializer(serializers.ModelSerializer):
    class Meta:
        model = AlertEvent
        fields = '__all__'
