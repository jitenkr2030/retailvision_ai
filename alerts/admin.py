from django.contrib import admin
from .models import AlertRule, AlertEvent, Notification


@admin.register(AlertRule)
class AlertRuleAdmin(admin.ModelAdmin):
    list_display = ('name', 'store', 'code', 'severity', 'enabled')
    list_filter = ('severity', 'enabled')


@admin.register(AlertEvent)
class AlertEventAdmin(admin.ModelAdmin):
    list_display = ('title', 'store', 'severity', 'status', 'triggered_at')
    list_filter = ('severity', 'status')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('event', 'channel', 'delivered', 'sent_at')
