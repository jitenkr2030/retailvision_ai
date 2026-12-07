"""Analytics module views — one page per module (A through H)."""

from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Sum
from django.shortcuts import render

from core.models import Store, Camera
from analytics.models import (
    FootfallDaily, FootfallHourly, FootfallEvent, ZoneDwell, MovementEvent,
    HeatmapSnapshot, ShelfEngagement, ConversionDaily, CategorySales,
    QueueSnapshot, StaffCoverage, DemographicSnapshot,
)
from dashboard.views import _get_current_store


# ------------------------- A. Footfall Analytics -------------------------

@login_required
def footfall(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start30 = today - timedelta(days=29)
    start7 = today - timedelta(days=6)

    daily = list(FootfallDaily.objects.filter(store=store, date__gte=start30).order_by('date'))
    hourly_avg = list(FootfallHourly.objects.filter(store=store, date__gte=start7).values('hour').annotate(
        avg_visitors=Avg('visitors'), avg_occupancy=Avg('occupancy'),
    ).order_by('hour'))
    recent_events = FootfallEvent.objects.filter(store=store).order_by('-timestamp')[:30]

    # weekday vs weekend
    weekday_total = sum(r.total_visitors for r in daily if not r.weekend)
    weekend_total = sum(r.total_visitors for r in daily if r.weekend)
    weekday_days = max(1, sum(1 for r in daily if not r.weekend))
    weekend_days = max(1, sum(1 for r in daily if r.weekend))

    ctx = {
        'store': store, 'module': 'footfall',
        'daily': daily,
        'daily_labels': [r.date.strftime('%d %b') for r in daily],
        'daily_visitors': [r.total_visitors for r in daily],
        'daily_new': [r.new_visitors for r in daily],
        'daily_repeat': [r.repeat_visitors for r in daily],
        'hourly_avg': hourly_avg,
        'hourly_labels': [f"{h['hour']:02d}:00" for h in hourly_avg],
        'hourly_visitors': [round(h['avg_visitors'], 1) for h in hourly_avg],
        'hourly_occupancy': [round(h['avg_occupancy'], 1) for h in hourly_avg],
        'weekday_avg': weekday_total // weekday_days,
        'weekend_avg': weekend_total // weekend_days,
        'recent_events': recent_events,
        'total_30d': sum(r.total_visitors for r in daily),
        'avg_visit_30d': round(sum(r.avg_visit_minutes for r in daily) / max(1, len(daily)), 1),
        'peak_hour_30d': max(daily, key=lambda r: r.peak_hour_visitors).peak_hour if daily else 0,
    }
    return render(request, 'analytics/footfall.html', ctx)


# ------------------------- B. Movement & Behaviour -------------------------

@login_required
def movement(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start7 = today - timedelta(days=6)

    zone_dwell = list(ZoneDwell.objects.filter(store=store, date__gte=start7).values('zone_id', 'zone_name').annotate(
        visits=Sum('visits'), avg_dwell=Avg('avg_dwell_seconds'),
    ).order_by('-visits'))

    # Entry-to-exit analysis: rough estimate using first & last movement per visitor
    recent_moves = MovementEvent.objects.filter(store=store).order_by('-timestamp')[:50]

    # Build a movement path summary: zone -> avg visits
    zone_labels = [z['zone_name'] for z in zone_dwell] or ['—']
    zone_visits = [z['visits'] for z in zone_dwell]
    zone_dwell_avg = [round(z['avg_dwell'], 1) for z in zone_dwell]

    ctx = {
        'store': store, 'module': 'movement',
        'zone_dwell': zone_dwell,
        'zone_labels': zone_labels,
        'zone_visits': zone_visits,
        'zone_dwell_avg': zone_dwell_avg,
        'recent_moves': recent_moves,
        'top_visited': zone_dwell[:3],
        'least_visited': list(reversed(zone_dwell[-3:])) if zone_dwell else [],
    }
    return render(request, 'analytics/movement.html', ctx)


# ------------------------- C. AI Store Heatmaps -------------------------

@login_required
def heatmap(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    snap = HeatmapSnapshot.objects.filter(store=store).order_by('-date').first()

    # If no snapshot, render an empty grid
    if not snap:
        snap = HeatmapSnapshot(store=store, date=today, matrix=[[0.0]*16 for _ in range(12)])

    ctx = {
        'store': store, 'module': 'heatmap',
        'snapshot': snap,
        'matrix_json': snap.matrix,
        'top_zones': snap.top_zones,
        'dead_zones': snap.dead_zones,
    }
    return render(request, 'analytics/heatmap.html', ctx)


# ------------------------- D. Product & Shelf Intelligence -------------------------

@login_required
def shelf(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start7 = today - timedelta(days=6)
    start30 = today - timedelta(days=29)

    shelves = list(ShelfEngagement.objects.filter(store=store, date__gte=start7).values('zone_id', 'zone_name', 'is_promotional').annotate(
        approaches=Sum('approaches'),
        avg_dwell=Avg('avg_dwell_seconds'),
        picks=Sum('pick_events'),
        returns=Sum('return_events'),
        empty_min=Sum('empty_shelf_detected_minutes'),
    ).order_by('-approaches'))

    # Trend of pick events over 30 days
    trend = list(ShelfEngagement.objects.filter(store=store, date__gte=start30).values('date').annotate(
        picks=Sum('pick_events'), approaches=Sum('approaches'),
    ).order_by('date'))
    trend_labels = [r['date'].strftime('%d %b') for r in trend]
    trend_picks = [r['picks'] for r in trend]
    trend_approaches = [r['approaches'] for r in trend]

    ctx = {
        'store': store, 'module': 'shelf',
        'shelves': shelves,
        'trend_labels': trend_labels,
        'trend_picks': trend_picks,
        'trend_approaches': trend_approaches,
        'promotional': [s for s in shelves if s['is_promotional']],
        'note': 'CCTV alone cannot reliably establish that a customer purchased a product. Product interaction is correlated with POS billing data for stronger commercial insights.',
    }
    return render(request, 'analytics/shelf.html', ctx)


# ------------------------- E. Customer Conversion Intelligence -------------------------

@login_required
def conversion(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start30 = today - timedelta(days=29)

    rows = list(ConversionDaily.objects.filter(store=store, date__gte=start30).order_by('date'))
    labels = [r.date.strftime('%d %b') for r in rows]
    visitors = [r.visitors for r in rows]
    txns = [r.transactions for r in rows]
    conv = [r.conversion_rate for r in rows]
    revenue = [int(r.revenue) for r in rows]

    avg_conv = round(sum(conv) / max(1, len(conv)), 2) if conv else 0
    avg_bill = round(sum(r.avg_bill_value for r in rows) / max(1, len(rows)), 2) if rows else 0

    # Best-performing hour
    best_hour = max(rows, key=lambda r: r.best_hour_conversion).best_hour if rows else 0

    # Footfall vs sales gap detection
    gap_days = [r for r in rows if r.conversion_rate < 12]

    # Category sales (last 7 days)
    start7 = today - timedelta(days=6)
    cats = list(CategorySales.objects.filter(store=store, date__gte=start7).values('category').annotate(
        revenue=Sum('revenue'), transactions=Sum('transactions'),
    ).order_by('-revenue'))

    ctx = {
        'store': store, 'module': 'conversion',
        'rows': rows,
        'labels': labels,
        'visitors': visitors,
        'txns': txns,
        'conv': conv,
        'revenue': revenue,
        'visitors_30d': sum(visitors),
        'txns_30d': sum(txns),
        'revenue_30d': sum(revenue),
        'avg_conv': avg_conv,
        'avg_bill': avg_bill,
        'best_hour': best_hour,
        'gap_days': gap_days,
        'categories': cats,
        'cat_labels': [c['category'] for c in cats],
        'cat_revenue': [int(c['revenue']) for c in cats],
        'cat_txns': [c['transactions'] for c in cats],
    }
    return render(request, 'analytics/conversion.html', ctx)


# ------------------------- F. Queue & Checkout Intelligence -------------------------

@login_required
def queue(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start7 = today - timedelta(days=6)

    by_hour = list(QueueSnapshot.objects.filter(store=store, date__gte=start7).values('hour').annotate(
        avg_len=Avg('queue_length'), avg_wait=Avg('avg_wait_seconds'),
        avg_util=Avg('utilization_pct'), abandons=Sum('abandonment_events'),
    ).order_by('hour'))

    labels = [f'{r["hour"]:02d}:00' for r in by_hour]
    queue_len = [round(r['avg_len'], 1) for r in by_hour]
    wait = [round(r['avg_wait'], 1) for r in by_hour]
    util = [round(r['avg_util'], 1) for r in by_hour]
    abandons = [r['abandons'] for r in by_hour]

    peak = max(by_hour, key=lambda r: r['avg_len']) if by_hour else None

    ctx = {
        'store': store, 'module': 'queue',
        'by_hour': by_hour,
        'labels': labels,
        'queue_len': queue_len,
        'wait': wait,
        'util': util,
        'abandons': abandons,
        'peak': peak,
        'total_abandons': sum(abandons),
    }
    return render(request, 'analytics/queue.html', ctx)


# ------------------------- G. Staff Performance & Store Operations -------------------------

@login_required
def staff(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start7 = today - timedelta(days=6)

    by_hour = list(StaffCoverage.objects.filter(store=store, date__gte=start7).values('hour').annotate(
        staff=Avg('staff_present'), wait=Avg('avg_service_wait_seconds'),
        covered_pct=Avg('service_zone_covered'),
    ).order_by('hour'))

    labels = [f'{r["hour"]:02d}:00' for r in by_hour]
    staff_avg = [round(r['staff'], 1) for r in by_hour]
    wait_avg = [round(r['wait'], 1) for r in by_hour]
    coverage_pct = [round(100 * r['covered_pct'], 1) for r in by_hour]

    ctx = {
        'store': store, 'module': 'staff',
        'by_hour': by_hour,
        'labels': labels,
        'staff_avg': staff_avg,
        'wait_avg': wait_avg,
        'coverage_pct': coverage_pct,
        'note': 'We avoid individual productivity scores or emotion-based employee judgments based on CCTV. This module focuses on coverage and service availability.',
    }
    return render(request, 'analytics/staff.html', ctx)


# ------------------------- H. Customer Demographics -------------------------

@login_required
def demographics(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start30 = today - timedelta(days=29)

    rows = list(DemographicSnapshot.objects.filter(store=store, date__gte=start30).order_by('date'))
    labels = [r.date.strftime('%d %b') for r in rows]
    young = [r.age_young for r in rows]
    adult = [r.age_adult for r in rows]
    senior = [r.age_senior for r in rows]

    totals = {
        'young': sum(young),
        'adult': sum(adult),
        'senior': sum(senior),
    }
    grand = sum(totals.values())
    pct = {
        'young': round(100 * totals['young'] / max(1, grand), 1),
        'adult': round(100 * totals['adult'] / max(1, grand), 1),
        'senior': round(100 * totals['senior'] / max(1, grand), 1),
    }

    ctx = {
        'store': store, 'module': 'demographics',
        'rows': rows,
        'labels': labels,
        'young': young, 'adult': adult, 'senior': senior,
        'totals': totals, 'pct': pct,
        'note': 'We exclude facial recognition, identity matching, sensitive attribute inference and emotion detection. These are unnecessary for retail decisions and introduce privacy / accuracy risks.',
    }
    return render(request, 'analytics/demographics.html', ctx)


# ------------------------- Cameras -------------------------

@login_required
def cameras(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    cams = list(Camera.objects.filter(store=store))
    ctx = {
        'store': store, 'module': 'cameras',
        'cameras': cams,
        'online': sum(1 for c in cams if c.status == 'online'),
        'offline': sum(1 for c in cams if c.status == 'offline'),
        'maintenance': sum(1 for c in cams if c.status == 'maintenance'),
    }
    return render(request, 'analytics/cameras.html', ctx)
