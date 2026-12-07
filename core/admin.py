"""Admin registrations for the core app."""

from django.contrib import admin
from django.utils.html import format_html

from .models import (
    Organization, SubscriptionPlan, User, Store, Camera, POSIntegration,
)


@admin.register(SubscriptionPlan)
class SubscriptionPlanAdmin(admin.ModelAdmin):
    list_display = ('name', 'price_inr_monthly', 'camera_min', 'camera_max', 'max_stores', 'is_popular')
    list_editable = ('is_popular',)
    ordering = ('sort_order',)


@admin.register(Organization)
class OrganizationAdmin(admin.ModelAdmin):
    list_display = ('name', 'slug', 'industry', 'subscription_plan', 'subscription_status', 'is_active')
    list_filter = ('industry', 'subscription_status', 'is_active')
    search_fields = ('name', 'slug')


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ('username', 'email', 'organization', 'role', 'is_staff')
    list_filter = ('role', 'is_staff')


@admin.register(Store)
class StoreAdmin(admin.ModelAdmin):
    list_display = ('name', 'code', 'organization', 'city', 'is_active')
    list_filter = ('organization', 'is_active')
    search_fields = ('name', 'code', 'city')


@admin.register(Camera)
class CameraAdmin(admin.ModelAdmin):
    list_display = ('name', 'store', 'location', 'status', 'last_heartbeat')
    list_filter = ('status', 'store__organization')

    def status_badge(self, obj):
        color = {'online': 'green', 'offline': 'red', 'maintenance': 'orange'}.get(obj.status, 'gray')
        return format_html('<span style="color:{}">●</span> {}', color, obj.get_status_display())
    status_badge.short_description = 'Status'


@admin.register(POSIntegration)
class POSIntegrationAdmin(admin.ModelAdmin):
    list_display = ('store', 'provider', 'is_connected', 'last_sync_at')
