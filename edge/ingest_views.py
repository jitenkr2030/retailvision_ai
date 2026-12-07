"""
Real-time event ingestion from on-premise edge devices.

This is the actual endpoint the edge device client pushes anonymized
events to. Authentication is via the organization's API key
(`X-API-Key` header) — no Django session needed, because the edge
device is a machine, not a user.

Endpoints:
    POST /api/ingest/events/       bulk events (footfall_entry / footfall_exit /
                                   zone_enter / zone_leave / occupancy /
                                   queue_snapshot)
    POST /api/ingest/heartbeat/    edge device status heartbeat
    POST /api/ingest/journey/      complete a customer journey record

In production this endpoint would also write to a queue (Celery/Redis)
for streaming analytics rollups. Here we write directly to the
analytics models for simplicity.
"""

import hashlib
import logging
from datetime import datetime, timezone
from typing import Optional

from django.db import transaction
from django.utils import timezone as django_tz
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response

from core.models import Store, Camera, Organization
from analytics.models import (
    FootfallEvent, FootfallHourly, FootfallDaily, MovementEvent,
    ZoneDwell, QueueSnapshot,
)
from edge.models import EdgeDevice, CustomerJourney

log = logging.getLogger("ingest")


def _resolve_org(api_key: str) -> Optional[Organization]:
    if not api_key:
        return None
    return Organization.objects.filter(api_key=api_key, is_active=True).first()


def _authenticate(request) -> Optional[Organization]:
    api_key = request.headers.get('X-API-Key', '').strip()
    return _resolve_org(api_key)


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def ingest_events(request):
    """Bulk ingest anonymized events from an edge device."""
    org = _authenticate(request)
    if not org:
        return Response({'detail': 'Invalid or missing API key'},
                        status=status.HTTP_401_UNAUTHORIZED)

    events = request.data.get('events', [])
    if not isinstance(events, list) or not events:
        return Response({'detail': 'No events provided'}, status=status.HTTP_400_BAD_REQUEST)

    accepted, errors = 0, []
    for ev in events:
        try:
            _apply_event(org, ev)
            accepted += 1
        except Exception as e:
            log.warning("Ingest error for event %s: %s", ev.get('event_type'), e)
            errors.append(str(e))

    return Response({
        'accepted': accepted,
        'rejected': len(errors),
        'errors': errors[:10],
    }, status=status.HTTP_200_OK if accepted else status.HTTP_400_BAD_REQUEST)


@transaction.atomic
def _apply_event(org: Organization, ev: dict):
    store_id = ev.get('store_id')
    camera_id = ev.get('camera_id')
    store = Store.objects.filter(id=store_id, organization=org).first()
    if not store:
        raise ValueError(f"store_id {store_id} not found in org")
    camera = None
    if camera_id:
        camera = Camera.objects.filter(id=camera_id, store=store).first()

    etype = ev.get('event_type')
    ts_str = ev.get('timestamp')
    ts = _parse_ts(ts_str)
    visitor_token = ev.get('visitor_token', '')
    zone_id = ev.get('zone_id', '')
    value = float(ev.get('value', 0) or 0)
    meta = ev.get('meta') or {}

    if etype == 'footfall_entry':
        FootfallEvent.objects.create(
            store=store, camera=camera, direction='entry',
            timestamp=ts, visitor_token=visitor_token,
            is_staff=meta.get('is_staff', False),
        )
        _bump_hourly(store, ts, entries=1)

    elif etype == 'footfall_exit':
        FootfallEvent.objects.create(
            store=store, camera=camera, direction='exit',
            timestamp=ts, visitor_token=visitor_token,
            is_staff=meta.get('is_staff', False),
        )
        _bump_hourly(store, ts, exits=1)
        # visitor_token-level dwell value carries the visit duration
        if value > 0:
            _accumulate_dwell(store, ts, value)

    elif etype == 'zone_enter' or etype == 'zone_leave':
        MovementEvent.objects.create(
            store=store, zone_id=zone_id, visitor_token=visitor_token,
            action='enter' if etype == 'zone_enter' else 'leave',
            timestamp=ts,
        )

    elif etype == 'occupancy':
        # meta carries per-zone counts as a snapshot
        per_zone = meta.get('per_zone', {})
        for zid, count in per_zone.items():
            _bump_occupancy(store, ts, count)

    elif etype == 'queue_snapshot':
        QueueSnapshot.objects.update_or_create(
            store=store, date=ts.date(), hour=ts.hour, counter=meta.get('counter', 'Counter-1'),
            defaults={
                'queue_length': float(meta.get('queue_length', value)),
                'avg_wait_seconds': float(meta.get('wait_estimate', 0)),
                'utilization_pct': min(100.0, float(meta.get('queue_length', 0)) * 8),
                'abandonment_events': 0,
            },
        )

    else:
        raise ValueError(f"unknown event_type: {etype}")


def _parse_ts(ts_str):
    if not ts_str:
        return django_tz.now()
    try:
        dt = datetime.fromisoformat(ts_str.replace('Z', '+00:00'))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except Exception:
        return django_tz.now()


def _bump_hourly(store, ts, entries=0, exits=0):
    """Increment hourly footfall counters in place."""
    from django.db.models import F
    obj, created = FootfallHourly.objects.get_or_create(
        store=store, date=ts.date(), hour=ts.hour,
        defaults={'visitors': entries, 'entries': entries, 'exits': exits, 'occupancy': 0},
    )
    if not created:
        obj.visitors = (obj.visitors or 0) + entries
        obj.entries = (obj.entries or 0) + entries
        obj.exits = (obj.exits or 0) + exits
        obj.occupancy = max(0, (obj.occupancy or 0) + entries - exits)
        obj.save()


def _bump_occupancy(store, ts, count):
    """Update the latest hourly occupancy row to reflect the snapshot."""
    obj, _ = FootfallHourly.objects.get_or_create(
        store=store, date=ts.date(), hour=ts.hour,
        defaults={'visitors': 0, 'entries': 0, 'exits': 0, 'occupancy': int(count)},
    )
    obj.occupancy = int(count)
    obj.save()


def _accumulate_dwell(store, ts, duration_seconds):
    """Roll the per-visit duration into the daily average.

    Simple incremental average: keep a visitors counter and a total
    seconds counter on FootfallDaily, then recompute avg_visit_minutes.
    """
    obj, created = FootfallDaily.objects.get_or_create(
        store=store, date=ts.date(),
        defaults={
            'total_visitors': 0, 'new_visitors': 0, 'repeat_visitors': 0,
            'staff_count': 0, 'avg_visit_minutes': 0,
            'peak_hour': ts.hour, 'peak_hour_visitors': 0, 'weekend': ts.weekday() >= 5,
        },
    )
    # Treat each exit as one visitor
    obj.total_visitors = (obj.total_visitors or 0) + 1
    cur_minutes = obj.avg_visit_minutes or 0
    new_minutes = duration_seconds / 60.0
    n = obj.total_visitors
    obj.avg_visit_minutes = round(((cur_minutes * (n - 1)) + new_minutes) / n, 2)
    obj.save()


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def ingest_heartbeat(request):
    """Edge device heartbeat — updates EdgeDevice.last_heartbeat + status."""
    org = _authenticate(request)
    if not org:
        return Response({'detail': 'Invalid API key'}, status=status.HTTP_401_UNAUTHORIZED)
    store_id = request.data.get('store_id')
    store = Store.objects.filter(id=store_id, organization=org).first()
    if not store:
        return Response({'detail': 'Store not found'}, status=status.HTTP_404_NOT_FOUND)

    device_id = request.data.get('device_id') or f'edge-{store.code}'
    device, _ = EdgeDevice.objects.update_or_create(
        store=store, device_id=device_id,
        defaults={
            'name': f'Edge {store.code}',
            'status': request.data.get('status', 'online'),
            'last_heartbeat': django_tz.now(),
            'last_metrics': {
                'fps': float(request.data.get('fps', 0) or 0),
                'camera_id': request.data.get('camera_id'),
            },
        },
    )
    return Response({'device_id': device.device_id, 'status': device.status})


@api_view(['POST'])
@authentication_classes([])
@permission_classes([AllowAny])
def ingest_journey(request):
    """Persist a complete customer journey record from the edge device."""
    org = _authenticate(request)
    if not org:
        return Response({'detail': 'Invalid API key'}, status=status.HTTP_401_UNAUTHORIZED)
    data = request.data
    store = Store.objects.filter(id=data.get('store_id'), organization=org).first()
    if not store:
        return Response({'detail': 'Store not found'}, status=status.HTTP_404_NOT_FOUND)
    entry_at = _parse_ts(data.get('entry_at'))
    exit_at = _parse_ts(data.get('exit_at')) if data.get('exit_at') else None
    duration = (exit_at - entry_at).total_seconds() if exit_at else 0
    CustomerJourney.objects.create(
        store=store,
        visitor_token=data.get('visitor_token', ''),
        entry_at=entry_at, exit_at=exit_at,
        duration_seconds=duration,
        zones_visited=len([p for p in data.get('path', []) if p.get('action') == 'enter']),
        path=data.get('path', []),
        date=entry_at.date(),
    )
    return Response({'status': 'ok'}, status=status.HTTP_201_CREATED)
