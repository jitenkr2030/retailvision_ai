"""Dashboard views — main landing after login + KPI cards + charts."""

from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Sum
from django.shortcuts import render

from core.models import Store, Camera, Organization
from analytics.models import (
    FootfallDaily, FootfallHourly, ConversionDaily, QueueSnapshot,
    ShelfEngagement, ZoneDwell, CategorySales,
)
from alerts.models import AlertEvent


def _get_current_store(request):
    """Resolve the active store for the user's tenant."""
    sid = request.session.get('current_store_id')
    org = request.user.organization
    if not org:
        return None
    qs = Store.objects.filter(organization=org, is_active=True)
    store = qs.filter(id=sid).first() if sid else None
    if not store:
        store = qs.first()
    if store:
        request.session['current_store_id'] = store.id
    return store


def _kpi_pack(store):
    """Today / yesterday KPI comparison."""
    today = date.today()
    yesterday = today - timedelta(days=1)
    last7_start = today - timedelta(days=6)

    foot_today = FootfallDaily.objects.filter(store=store, date=today).first()
    foot_yesterday = FootfallDaily.objects.filter(store=store, date=yesterday).first()
    conv_today = ConversionDaily.objects.filter(store=store, date=today).first()
    conv_yesterday = ConversionDaily.objects.filter(store=store, date=yesterday).first()

    # 7-day totals for context
    last7 = list(FootfallDaily.objects.filter(store=store, date__gte=last7_start))
    last7_conv = list(ConversionDaily.objects.filter(store=store, date__gte=last7_start))
    visitors_7d = sum(r.total_visitors for r in last7)
    txns_7d = sum(r.transactions for r in last7_conv)
    revenue_7d = sum(r.revenue for r in last7_conv)
    conv_7d_avg = round(sum(r.conversion_rate for r in last7_conv) / max(1, len(last7_conv)), 1) if last7_conv else 0

    return {
        'today': today,
        'foot_today': foot_today,
        'foot_yesterday': foot_yesterday,
        'conv_today': conv_today,
        'conv_yesterday': conv_yesterday,
        'visitors_7d': visitors_7d,
        'txns_7d': txns_7d,
        'revenue_7d': int(revenue_7d),
        'conv_7d_avg': conv_7d_avg,
    }


def _delta(today, yesterday, field):
    if not today or not yesterday:
        return None
    a = getattr(today, field) or 0
    b = getattr(yesterday, field) or 0
    if not b:
        return None
    return round(100 * (a - b) / b, 1)


@login_required
def home(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    org = request.user.organization

    kpi = _kpi_pack(store)
    today = kpi['today']

    # Footfall by hour (today)
    hourly = list(FootfallHourly.objects.filter(store=store, date=today).order_by('hour'))
    hourly_labels = [f'{r.hour:02d}:00' for r in hourly] or [f'{h:02d}:00' for h in range(9, 21)]
    hourly_data = [r.visitors for r in hourly]

    # 14-day footfall trend
    start14 = today - timedelta(days=13)
    trend = list(FootfallDaily.objects.filter(store=store, date__gte=start14).order_by('date'))
    trend_labels = [r.date.strftime('%d %b') for r in trend]
    trend_visitors = [r.total_visitors for r in trend]
    trend_conv = []
    conv_by_date = {c.date: c.conversion_rate for c in ConversionDaily.objects.filter(store=store, date__gte=start14)}
    for r in trend:
        trend_conv.append(conv_by_date.get(r.date, 0))

    # Top zones by visits (last 7 days)
    start7 = today - timedelta(days=6)
    zones = list(ZoneDwell.objects.filter(store=store, date__gte=start7).values('zone_name').annotate(
        visits=Sum('visits'), avg_dwell=Avg('avg_dwell_seconds'),
    ).order_by('-visits')[:6])
    zone_labels = [z['zone_name'] for z in zones]
    zone_visits = [z['visits'] for z in zones]

    # Category sales last 7 days
    cats = list(CategorySales.objects.filter(store=store, date__gte=start7).values('category').annotate(
        revenue=Sum('revenue'), transactions=Sum('transactions'),
    ).order_by('-revenue')[:5])
    cat_labels = [c['category'] for c in cats]
    cat_revenue = [int(c['revenue']) for c in cats]

    # AI recommendations (rule-based insights)
    recommendations = _build_recommendations(store, kpi, hourly, trend)

    # Recent alerts
    alerts = AlertEvent.objects.filter(store=store).order_by('-triggered_at')[:5]

    # Cameras status
    cameras = list(Camera.objects.filter(store=store))
    cameras_online = sum(1 for c in cameras if c.status == 'online')

    ctx = {
        'store': store,
        'stores': Store.objects.filter(organization=org, is_active=True),
        'org': org,
        'cameras': cameras,
        'cameras_online': cameras_online,
        'cameras_total': len(cameras),
        'kpi': kpi,
        'visitors_delta': _delta(kpi['foot_today'], kpi['foot_yesterday'], 'total_visitors'),
        'conversion_delta': _delta(kpi['conv_today'], kpi['conv_yesterday'], 'conversion_rate'),
        'revenue_delta': _delta(kpi['conv_today'], kpi['conv_yesterday'], 'revenue'),
        'txn_delta': _delta(kpi['conv_today'], kpi['conv_yesterday'], 'transactions'),
        'hourly_labels': hourly_labels,
        'hourly_data': hourly_data,
        'trend_labels': trend_labels,
        'trend_visitors': trend_visitors,
        'trend_conv': trend_conv,
        'zone_labels': zone_labels,
        'zone_visits': zone_visits,
        'cat_labels': cat_labels,
        'cat_revenue': cat_revenue,
        'recommendations': recommendations,
        'alerts': alerts,
    }
    return render(request, 'dashboard/home.html', ctx)


def _build_recommendations(store, kpi, hourly, trend):
    recs = []
    today = kpi['today']

    # 1. Evening peak
    if hourly:
        peak = max(hourly, key=lambda r: r.visitors)
        if peak.visitors > 0:
            recs.append({
                'icon': 'clock',
                'title': 'Peak traffic window',
                'text': f'Visitor traffic is highest around {peak.hour:02d}:00 today ({peak.visitors} visitors). Consider additional checkout capacity during this period.',
            })

    # 2. Queue congestion
    start7 = today - timedelta(days=6)
    qavg = QueueSnapshot.objects.filter(store=store, date__gte=start7).aggregate(a=Avg('queue_length'))['a'] or 0
    if qavg > 3.5:
        recs.append({
            'icon': 'alert',
            'title': 'Checkout congestion observed',
            'text': f'Average queue length over the last 7 days is {qavg:.1f}. Open a second counter during evening peak hours to reduce abandonment.',
        })

    # 3. Low conversion
    if kpi.get('conv_7d_avg', 0) and kpi['conv_7d_avg'] < 15:
        recs.append({
            'icon': 'trend',
            'title': 'Conversion below target',
            'text': f'7-day conversion is {kpi["conv_7d_avg"]}%, below the 15% benchmark. Investigate shelf engagement and queue patterns for the weakest day.',
        })

    # 4. Dead zones
    dead = ZoneDwell.objects.filter(store=store, date__gte=start7).values('zone_name').annotate(
        visits=Sum('visits')).order_by('visits').first()
    if dead and (dead['visits'] or 0) < 50:
        recs.append({
            'icon': 'map',
            'title': 'Low-attention zone detected',
            'text': f'"{dead["zone_name"]}" received only {dead["visits"]} visits this week. Consider repositioning displays or relocating slow-moving stock.',
        })

    # 5. Trend up/down
    if len(trend) >= 7:
        last7 = sum(r.total_visitors for r in trend[-7:])
        prev7 = sum(r.total_visitors for r in trend[-14:-7]) if len(trend) >= 14 else None
        if prev7:
            pct = round(100 * (last7 - prev7) / prev7, 1)
            if pct > 5:
                recs.append({
                    'icon': 'trend-up',
                    'title': 'Traffic trending up',
                    'text': f'Footfall is up {pct}% week over week ({last7:,} vs {prev7:,}). Ensure staffing and stock levels match the increased demand.',
                })
            elif pct < -5:
                recs.append({
                    'icon': 'trend-down',
                    'title': 'Traffic trending down',
                    'text': f'Footfall is down {abs(pct)}% week over week ({last7:,} vs {prev7:,}). Consider promotional activity or marketing outreach.',
                })

    if not recs:
        recs.append({
            'icon': 'check',
            'title': 'All systems nominal',
            'text': 'No critical recommendations at this time. Store metrics are within expected ranges.',
        })
    return recs[:5]
