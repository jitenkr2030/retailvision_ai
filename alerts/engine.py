"""Alerts rules engine — evaluates rules against latest analytics.

In production this would run as a Celery beat task every few minutes.
For the sandbox demo it's exposed via a management command and called
on-demand from the dashboard.
"""

from datetime import date, timedelta

from django.db.models import Avg, Sum
from django.utils import timezone

from core.models import Camera
from analytics.models import (
    FootfallDaily, FootfallHourly, QueueSnapshot, ShelfEngagement,
    StaffCoverage, ConversionDaily,
)
from .models import AlertRule, AlertEvent


def _latest(store, model, **filters):
    # Order only by fields that exist on this model
    meta = model._meta
    order_fields = []
    for f in ('-date', '-hour', '-id'):
        name = f.lstrip('-')
        if name in [f.name for f in meta.fields]:
            order_fields.append(f)
    qs = model.objects.filter(store=store, **filters).order_by(*order_fields)
    return qs.first()


def evaluate_rules(store):
    """Evaluate every enabled rule for a store; fire new events as needed."""
    fired = []
    today = date.today()
    yesterday = today - timedelta(days=1)

    for rule in AlertRule.objects.filter(store=store, enabled=True):
        # Avoid spamming: skip if same rule fired in the last 6 hours
        if AlertEvent.objects.filter(
            rule=rule, triggered_at__gte=timezone.now() - timedelta(hours=6),
        ).exists():
            continue

        triggered = False
        msg = ''

        if rule.code == 'footfall_gt':
            latest = _latest(store, FootfallDaily)
            if latest and latest.total_visitors > 600:
                triggered, msg = True, f'{latest.total_visitors} visitors on {latest.date} (threshold 600).'

        elif rule.code == 'queue_gt':
            latest = _latest(store, QueueSnapshot)
            if latest and latest.queue_length > 6:
                triggered, msg = True, f'Queue length {latest.queue_length} at {latest.date} {latest.hour}:00 (threshold 6).'

        elif rule.code == 'engagement_lt':
            latest = ShelfEngagement.objects.filter(
                store=store, is_promotional=False, date__gte=yesterday,
            ).values('zone_name').annotate(
                approaches=Sum('approaches'),
            ).order_by('approaches').first()
            if latest and (latest['approaches'] or 0) < 30:
                triggered, msg = True, f'Zone "{latest["zone_name"]}" had only {latest["approaches"]} approaches (threshold 30).'

        elif rule.code == 'occupancy_gt':
            latest = _latest(store, FootfallHourly)
            if latest and latest.occupancy > 80:
                triggered, msg = True, f'Occupancy {latest.occupancy} on {latest.date} {latest.hour}:00 (threshold 80).'

        elif rule.code == 'camera_offline':
            offline = Camera.objects.filter(store=store, status='offline').count()
            if offline > 0:
                triggered, msg = True, f'{offline} camera(s) currently offline.'

        elif rule.code == 'staff_lt':
            latest = _latest(store, StaffCoverage)
            if latest and latest.staff_present < 2:
                triggered, msg = True, f'Only {latest.staff_present} staff present at {latest.date} {latest.hour}:00 (threshold 2).'

        elif rule.code == 'conversion_lt':
            latest = _latest(store, ConversionDaily)
            if latest and latest.conversion_rate < 12:
                triggered, msg = True, f'Conversion {latest.conversion_rate}% on {latest.date} (threshold 12%).'

        if triggered:
            ev = AlertEvent.objects.create(
                rule=rule, store=store,
                severity=rule.severity,
                title=rule.name,
                message=msg or rule.condition,
            )
            # Deliver to matching webhooks (in production: queue as Celery task)
            try:
                from edge.webhooks import deliver_alert
                deliver_alert(ev)
            except Exception as e:
                import logging
                logging.getLogger('alerts').warning('webhook delivery failed: %s', e)
            fired.append(ev)

    return fired
