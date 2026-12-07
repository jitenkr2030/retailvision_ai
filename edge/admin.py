from django.contrib import admin
from .models import EdgeDevice, LiveSession, Webhook, CustomerJourney


@admin.register(EdgeDevice)
class EdgeDeviceAdmin(admin.ModelAdmin):
    list_display = ('name', 'store', 'device_id', 'status', 'last_heartbeat', 'firmware_version')
    list_filter = ('status',)


@admin.register(LiveSession)
class LiveSessionAdmin(admin.ModelAdmin):
    list_display = ('camera', 'edge_device', 'is_active', 'started_at', 'frames_served')


@admin.register(Webhook)
class WebhookAdmin(admin.ModelAdmin):
    list_display = ('name', 'store', 'url', 'enabled', 'events')


@admin.register(CustomerJourney)
class CustomerJourneyAdmin(admin.ModelAdmin):
    list_display = ('visitor_token', 'store', 'entry_at', 'exit_at', 'duration_seconds', 'zones_visited')
