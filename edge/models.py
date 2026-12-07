"""
Edge app — manages on-premise edge devices and live camera streaming.

Models:
    EdgeDevice:    a registered edge device (Raspberry Pi / Jetson / mini PC)
                   installed in a store. Holds an API key used for ingest
                   authentication.
    LiveSession:   an active MJPEG streaming session from an edge device,
                   consumed by the dashboard live camera view.
    Webhook:       outbound webhook configuration for alert delivery
                   (in addition to dashboard / email / WhatsApp).
    CustomerJourney: a single anonymized visitor's journey through the
                     store — sequence of zone enter/leave events with
                     timestamps. Used for funnel/path analysis.
"""

from django.db import models
from django.utils import timezone

from core.models import Store, Camera


class EdgeDevice(models.Model):
    """A registered on-premise AI edge device."""

    class Status(models.TextChoices):
        ONLINE = 'online', 'Online'
        OFFLINE = 'offline', 'Offline'
        DEGRADED = 'degraded', 'Degraded'

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='edge_devices')
    name = models.CharField(max_length=80)
    device_id = models.CharField(max_length=60, unique=True, help_text='Unique device hardware id')
    api_key = models.CharField(max_length=80, unique=True)
    hostname = models.CharField(max_length=120, blank=True)
    ip_address = models.CharField(max_length=40, blank=True)
    firmware_version = models.CharField(max_length=40, default='1.0.0')
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OFFLINE)
    last_heartbeat = models.DateTimeField(null=True, blank=True)
    last_metrics = models.JSONField(default=dict, blank=True)
    installed_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['-installed_at']

    def __str__(self):
        return f'{self.store.code} / {self.name}'


class LiveSession(models.Model):
    """An active MJPEG stream session produced by an edge device."""

    camera = models.ForeignKey(Camera, on_delete=models.CASCADE, related_name='live_sessions')
    edge_device = models.ForeignKey(EdgeDevice, on_delete=models.SET_NULL, null=True, blank=True)
    stream_url = models.CharField(max_length=240, help_text='MJPEG URL served by the edge device')
    is_active = models.BooleanField(default=True)
    started_at = models.DateTimeField(default=timezone.now)
    last_frame_at = models.DateTimeField(null=True, blank=True)
    frames_served = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-started_at']


class Webhook(models.Model):
    """Outbound webhook endpoint for alert delivery."""

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='webhooks')
    name = models.CharField(max_length=80)
    url = models.CharField(max_length=240)
    secret = models.CharField(max_length=80, blank=True, help_text='HMAC-signing secret')
    enabled = models.BooleanField(default=True)
    events = models.CharField(max_length=240, default='*', help_text='Comma-separated event codes; * = all')
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f'{self.store.code} / {self.name}'

    def matches(self, event_code: str) -> bool:
        if not self.enabled:
            return False
        if self.events.strip() == '*':
            return True
        return event_code in [e.strip() for e in self.events.split(',')]


class CustomerJourney(models.Model):
    """An anonymized visitor's path through the store.

    `path` is a list of {ts, zone_id, zone_name, action, dwell} entries.
    `visitor_token` is the same opaque hash used by the edge tracker.
    """

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='customer_journeys')
    visitor_token = models.CharField(max_length=40, db_index=True)
    entry_at = models.DateTimeField()
    exit_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.FloatField(default=0)
    zones_visited = models.PositiveIntegerField(default=0)
    path = models.JSONField(default=list)
    date = models.DateField(db_index=True)

    class Meta:
        ordering = ['-entry_at']
