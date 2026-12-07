"""
Alerts app — Smart Alerts & Notifications module (J).

AlertRule:    configuration per store (threshold / channel / severity)
AlertEvent:   a fired alert instance
Notification: a delivered notification (dashboard / email / WhatsApp)

Rules engine: `evaluate_rules()` runs against the latest analytics and
fires AlertEvent rows. In production this would be a Celery beat task.
"""

from django.db import models
from django.utils import timezone

from core.models import Store


class AlertRule(models.Model):
    class Severity(models.TextChoices):
        INFO = 'info', 'Info'
        WARNING = 'warning', 'Warning'
        CRITICAL = 'critical', 'Critical'

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='alert_rules')
    code = models.CharField(max_length=40)
    name = models.CharField(max_length=120)
    condition = models.CharField(max_length=120, help_text='Human-readable condition, e.g. visitors > 600')
    severity = models.CharField(max_length=10, choices=Severity.choices, default=Severity.WARNING)
    channel_dashboard = models.BooleanField(default=True)
    channel_email = models.BooleanField(default=False)
    channel_whatsapp = models.BooleanField(default=False)
    enabled = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [('store', 'code')]

    def __str__(self):
        return f'{self.store.code} / {self.name}'


class AlertEvent(models.Model):
    class Status(models.TextChoices):
        OPEN = 'open', 'Open'
        ACK = 'ack', 'Acknowledged'
        RESOLVED = 'resolved', 'Resolved'

    rule = models.ForeignKey(AlertRule, on_delete=models.CASCADE, related_name='events')
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='alert_events')
    title = models.CharField(max_length=120)
    message = models.TextField()
    severity = models.CharField(max_length=10, choices=AlertRule.Severity.choices)
    triggered_at = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.OPEN)
    acknowledged_at = models.DateTimeField(null=True, blank=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-triggered_at']

    def __str__(self):
        return f'[{self.severity.upper()}] {self.title}'


class Notification(models.Model):
    """A delivered notification record. Kept for audit / inbox."""

    class Channel(models.TextChoices):
        DASHBOARD = 'dashboard', 'Dashboard'
        EMAIL = 'email', 'Email'
        WHATSAPP = 'whatsapp', 'WhatsApp'

    event = models.ForeignKey(AlertEvent, on_delete=models.CASCADE, related_name='notifications')
    channel = models.CharField(max_length=10, choices=Channel.choices)
    sent_at = models.DateTimeField(default=timezone.now)
    recipient = models.CharField(max_length=120, blank=True)
    payload = models.JSONField(default=dict, blank=True)
    delivered = models.BooleanField(default=False)

    class Meta:
        ordering = ['-sent_at']
