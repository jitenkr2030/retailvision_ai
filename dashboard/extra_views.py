"""Multi-store comparison and reports/export views."""

import csv
from datetime import date, timedelta
from io import StringIO

from django.contrib.auth.decorators import login_required
from django.db.models import Sum, Avg
from django.http import HttpResponse, JsonResponse
from django.shortcuts import render

from core.models import Store
from analytics.models import (
    FootfallDaily, ConversionDaily, ZoneDwell, ShelfEngagement,
    QueueSnapshot, CategorySales,
)
from dashboard.views import _get_current_store


@login_required
def multi_store(request):
    """Cross-store comparison dashboard (only meaningful if org has >1 store)."""
    org = request.user.organization
    stores = list(Store.objects.filter(organization=org, is_active=True))
    today = date.today()
    start7 = today - timedelta(days=6)

    rows = []
    labels = []
    for s in stores:
        foot = list(FootfallDaily.objects.filter(store=s, date__gte=start7))
        conv = list(ConversionDaily.objects.filter(store=s, date__gte=start7))
        v7 = sum(r.total_visitors for r in foot)
        t7 = sum(r.transactions for r in conv)
        r7 = float(sum(r.revenue for r in conv))
        c7 = round(sum(r.conversion_rate for r in conv) / max(1, len(conv)), 2) if conv else 0
        rows.append({
            'store': s,
            'visitors_7d': v7,
            'txns_7d': t7,
            'revenue_7d': int(r7),
            'conversion_7d': c7,
            'avg_visit_min': round(sum(r.avg_visit_minutes for r in foot) / max(1, len(foot)), 1) if foot else 0,
        })
        labels.append(s.code)

    # Series for chart
    visitors_series = [r['visitors_7d'] for r in rows]
    revenue_series = [r['revenue_7d'] for r in rows]
    conversion_series = [r['conversion_7d'] for r in rows]

    return render(request, 'dashboard/multi_store.html', {
        'org': org, 'stores': stores,
        'rows': rows,
        'labels': labels,
        'visitors_series': visitors_series,
        'revenue_series': revenue_series,
        'conversion_series': conversion_series,
        'module': 'multi_store',
        'store': _get_current_store(request),
    })


@login_required
def reports(request):
    """Reports & export landing page."""
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start30 = today - timedelta(days=29)
    return render(request, 'dashboard/reports.html', {
        'store': store, 'module': 'reports',
        'start': start30, 'end': today,
    })


def _csv_response(filename: str, header: list, rows: list):
    sio = StringIO()
    w = csv.writer(sio)
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    resp = HttpResponse(sio.getvalue(), content_type='text/csv')
    resp['Content-Disposition'] = f'attachment; filename="{filename}"'
    return resp


@login_required
def export_footfall(request):
    store = _get_current_store(request)
    if not store:
        return HttpResponse(status=404)
    today = date.today()
    start = today - timedelta(days=89)
    rows = list(FootfallDaily.objects.filter(store=store, date__gte=start).order_by('date'))
    return _csv_response(
        f'footfall_{store.code}_{today}.csv',
        ['date', 'total_visitors', 'new_visitors', 'repeat_visitors', 'staff_count',
         'avg_visit_minutes', 'peak_hour', 'peak_hour_visitors', 'weekend'],
        [[r.date, r.total_visitors, r.new_visitors, r.repeat_visitors, r.staff_count,
          r.avg_visit_minutes, r.peak_hour, r.peak_hour_visitors, r.weekend] for r in rows],
    )


@login_required
def export_conversion(request):
    store = _get_current_store(request)
    if not store:
        return HttpResponse(status=404)
    today = date.today()
    start = today - timedelta(days=89)
    rows = list(ConversionDaily.objects.filter(store=store, date__gte=start).order_by('date'))
    return _csv_response(
        f'conversion_{store.code}_{today}.csv',
        ['date', 'visitors', 'transactions', 'revenue', 'avg_bill_value',
         'conversion_rate', 'best_hour', 'best_hour_conversion'],
        [[r.date, r.visitors, r.transactions, r.revenue, r.avg_bill_value,
          r.conversion_rate, r.best_hour, r.best_hour_conversion] for r in rows],
    )


@login_required
def export_shelf(request):
    store = _get_current_store(request)
    if not store:
        return HttpResponse(status=404)
    today = date.today()
    start = today - timedelta(days=29)
    rows = list(ShelfEngagement.objects.filter(store=store, date__gte=start).order_by('-date', 'zone_id'))
    return _csv_response(
        f'shelf_{store.code}_{today}.csv',
        ['date', 'zone_id', 'zone_name', 'approaches', 'avg_dwell_seconds',
         'pick_events', 'return_events', 'empty_shelf_detected_minutes', 'is_promotional'],
        [[r.date, r.zone_id, r.zone_name, r.approaches, r.avg_dwell_seconds,
          r.pick_events, r.return_events, r.empty_shelf_detected_minutes, r.is_promotional] for r in rows],
    )


@login_required
def export_categories(request):
    store = _get_current_store(request)
    if not store:
        return HttpResponse(status=404)
    today = date.today()
    start = today - timedelta(days=29)
    rows = list(CategorySales.objects.filter(store=store, date__gte=start).order_by('-date', '-revenue'))
    return _csv_response(
        f'categories_{store.code}_{today}.csv',
        ['date', 'category', 'transactions', 'revenue'],
        [[r.date, r.category, r.transactions, r.revenue] for r in rows],
    )


@login_required
def export_zones(request):
    store = _get_current_store(request)
    if not store:
        return HttpResponse(status=404)
    today = date.today()
    start = today - timedelta(days=29)
    rows = list(ZoneDwell.objects.filter(store=store, date__gte=start).order_by('-date', 'zone_id'))
    return _csv_response(
        f'zones_{store.code}_{today}.csv',
        ['date', 'zone_id', 'zone_name', 'visits', 'avg_dwell_seconds', 'total_dwell_seconds'],
        [[r.date, r.zone_id, r.zone_name, r.visits, r.avg_dwell_seconds, r.total_dwell_seconds] for r in rows],
    )
