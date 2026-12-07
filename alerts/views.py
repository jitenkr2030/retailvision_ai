"""Alerts views — list + acknowledge."""

from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from alerts.models import AlertEvent, AlertRule
from alerts.engine import evaluate_rules
from dashboard.views import _get_current_store


@login_required
def list_alerts(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    events = AlertEvent.objects.filter(store=store).order_by('-triggered_at')[:50]
    rules = AlertRule.objects.filter(store=store).order_by('severity', 'name')
    ctx = {
        'store': store, 'module': 'alerts',
        'events': events,
        'rules': rules,
        'open_count': sum(1 for e in events if e.status == 'open'),
    }
    return render(request, 'alerts/list.html', ctx)


@login_required
def ack(request, event_id):
    store = _get_current_store(request)
    ev = AlertEvent.objects.filter(store=store, id=event_id).first()
    if ev:
        ev.status = 'ack'
        ev.acknowledged_at = timezone.now()
        ev.save()
    return redirect('alerts:list')


@login_required
def resolve(request, event_id):
    store = _get_current_store(request)
    ev = AlertEvent.objects.filter(store=store, id=event_id).first()
    if ev:
        ev.status = 'resolved'
        ev.resolved_at = timezone.now()
        ev.save()
    return redirect('alerts:list')


@login_required
@require_http_methods(['GET', 'POST'])
def run_engine(request):
    store = _get_current_store(request)
    if store:
        fired = evaluate_rules(store)
        return render(request, 'alerts/run_result.html', {'store': store, 'fired': fired})
    return redirect('alerts:list')
