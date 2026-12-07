"""
Seed / demo-data generator for RetailVision AI.

Generates realistic-looking historical analytics for the demo
organization's stores so every dashboard renders with meaningful
numbers. In production these rows would be created by the on-premise
AI edge device pushing anonymized events to the cloud API.

Run with:
    python manage.py seed_demo
"""

import math
import random
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from core.models import Organization, Store, Camera, POSIntegration, SubscriptionPlan, User
from analytics.models import (
    FootfallDaily, FootfallHourly, FootfallEvent, ZoneDwell, MovementEvent,
    HeatmapSnapshot, ShelfEngagement, ConversionDaily, CategorySales,
    QueueSnapshot, StaffCoverage, DemographicSnapshot,
)
from alerts.models import AlertRule, AlertEvent


# ------------------------- helpers -------------------------

OPEN_HOUR = 9
CLOSE_HOUR = 21  # 9 AM .. 9 PM
HOURS = list(range(OPEN_HOUR, CLOSE_HOUR))

# Day-of-week multipliers — weekends stronger
DOW_MULT = {
    0: 0.85, 1: 0.90, 2: 0.95, 3: 1.00, 4: 1.20, 5: 1.55, 6: 1.45,
}

# Hour-of-day shape — peaks late evening
HOUR_SHAPE = {
    9: 0.30, 10: 0.50, 11: 0.70, 12: 0.95, 13: 0.85,
    14: 0.65, 15: 0.55, 16: 0.70, 17: 0.95, 18: 1.00,
    19: 0.95, 20: 0.80,
}

DEFAULT_ZONES = [
    {'id': 'ent', 'name': 'Entrance', 'type': 'entry'},
    {'id': 'grc', 'name': 'Grocery', 'type': 'shelf'},
    {'id': 'prod', 'name': 'Produce', 'type': 'shelf'},
    {'id': 'bvg', 'name': 'Beverages', 'type': 'shelf'},
    {'id': 'snk', 'name': 'Snacks', 'type': 'shelf'},
    {'id': 'dairy', 'name': 'Dairy', 'type': 'shelf'},
    {'id': 'home', 'name': 'Household', 'type': 'shelf'},
    {'id': 'promo', 'name': 'Promo Display', 'type': 'promo'},
    {'id': 'que', 'name': 'Checkout Queue', 'type': 'queue'},
    {'id': 'exit', 'name': 'Exit', 'type': 'exit'},
]

PROMO_ZONES = ['promo']
QUEUE_ZONES = ['que']

CATEGORIES_BY_INDUSTRY = {
    'supermarket': ['Grocery', 'Produce', 'Beverages', 'Snacks', 'Dairy', 'Household', 'Personal Care'],
    'fashion': ['Men', 'Women', 'Kids', 'Accessories', 'Footwear'],
    'electronics': ['Mobile', 'Laptop', 'Accessories', 'Audio', 'Appliances'],
    'pharmacy': ['OTC', 'Prescription', 'Wellness', 'Personal Care', 'Baby Care'],
    'mall': ['Apparel', 'Food Court', 'Electronics', 'Beauty', 'Books'],
    'restaurant': ['Beverages', 'Mains', 'Desserts', 'Snacks'],
    'other': ['Category A', 'Category B', 'Category C', 'Category D'],
}


def _date_range(days):
    today = date.today()
    return [today - timedelta(days=i) for i in range(days - 1, -1, -1)]


def _hourly_visitors(base_daily, dow, weekend):
    """Distribute daily visitors across opening hours using HOUR_SHAPE."""
    mult = DOW_MULT.get(dow, 1.0)
    daily_target = int(base_daily * mult)
    total_shape = sum(HOUR_SHAPE[h] for h in HOURS)
    out = {}
    for h in HOURS:
        v = int(daily_target * HOUR_SHAPE[h] / total_shape)
        v += random.randint(-3, 3)
        out[h] = max(0, v)
    return out, daily_target


def _grid(rows, cols, hotspots):
    """Build a heatmap matrix biased toward given hotspots [(r,c,weight)]."""
    matrix = []
    for r in range(rows):
        row = []
        for c in range(cols):
            v = 0.05 + random.random() * 0.10
            for hr, hc, hw in hotspots:
                d = math.sqrt((r - hr) ** 2 + (c - hc) ** 2)
                v += hw * math.exp(-(d * d) / 6)
            row.append(min(1.0, round(v, 3)))
        matrix.append(row)
    return matrix


# ------------------------- generator -------------------------

@transaction.atomic
def generate_demo_data(days=30):
    """Generate `days` of demo analytics for every active store."""
    rng = random.Random(42)

    for store in Store.objects.filter(is_active=True):
        industry = store.organization.industry
        base_daily = {
            'supermarket': 480, 'fashion': 220, 'electronics': 140,
            'pharmacy': 180, 'mall': 1100, 'restaurant': 320,
            'other': 260,
        }.get(industry, 300)

        zones = store.zones or DEFAULT_ZONES
        categories = CATEGORIES_BY_INDUSTRY.get(industry, CATEGORIES_BY_INDUSTRY['other'])

        for d in _date_range(days):
            dow = d.weekday()
            weekend = dow >= 5
            hourly, daily_total = _hourly_visitors(base_daily, dow, weekend)

            # Footfall daily
            new_v = int(daily_total * rng.uniform(0.55, 0.72))
            repeat_v = daily_total - new_v
            staff = rng.randint(3, 8)
            avg_visit = round(rng.uniform(7, 18), 1)
            peak_h = max(hourly, key=hourly.get)
            fdaily, _ = FootfallDaily.objects.update_or_create(
                store=store, date=d,
                defaults={
                    'total_visitors': daily_total,
                    'new_visitors': new_v,
                    'repeat_visitors': repeat_v,
                    'staff_count': staff,
                    'avg_visit_minutes': avg_visit,
                    'peak_hour': peak_h,
                    'peak_hour_visitors': hourly[peak_h],
                    'weekend': weekend,
                },
            )

            # Footfall hourly + occupancy running sum
            occupancy = 0
            for h, v in hourly.items():
                entries = v
                exits = max(0, occupancy + entries - rng.randint(2, max(3, entries // 2)))
                occupancy = max(0, occupancy + entries - exits)
                FootfallHourly.objects.update_or_create(
                    store=store, date=d, hour=h,
                    defaults={
                        'visitors': v, 'entries': entries, 'exits': exits,
                        'occupancy': occupancy,
                    },
                )

            # Zone dwell — distribute visitors across zones (excluding entry/exit/queue)
            shelf_zones = [z for z in zones if z.get('type') in ('shelf', 'promo')]
            zone_split = {}
            remaining = daily_total
            for i, z in enumerate(shelf_zones):
                if i == len(shelf_zones) - 1:
                    zone_split[z['id']] = max(0, remaining)
                else:
                    share = int(daily_total * rng.uniform(0.08, 0.18))
                    zone_split[z['id']] = share
                    remaining -= share

            for z in shelf_zones:
                visits = zone_split.get(z['id'], 0)
                dwell = rng.uniform(20, 120)
                ZoneDwell.objects.update_or_create(
                    store=store, date=d, zone_id=z['id'],
                    defaults={
                        'zone_name': z['name'],
                        'visits': visits,
                        'avg_dwell_seconds': round(dwell, 1),
                        'total_dwell_seconds': round(visits * dwell, 1),
                    },
                )

            # Heatmap — grid biased to grocery + promo
            hot = []
            for i, z in enumerate(shelf_zones):
                r = 2 + (i // 4) * 3
                c = (i % 4) * 4 + 1
                hot.append((r, c, rng.uniform(0.4, 0.8)))
            matrix = _grid(12, 16, hot)
            top = sorted(
                [{'zone': z['name'], 'visits': zone_split.get(z['id'], 0)} for z in shelf_zones],
                key=lambda x: -x['visits'],
            )[:3]
            dead = sorted(
                [{'zone': z['name'], 'visits': zone_split.get(z['id'], 0)} for z in shelf_zones],
                key=lambda x: x['visits'],
            )[:2]
            HeatmapSnapshot.objects.update_or_create(
                store=store, date=d,
                defaults={'matrix': matrix, 'top_zones': top, 'dead_zones': dead},
            )

            # Shelf engagement
            for z in shelf_zones:
                visits = zone_split.get(z['id'], 0)
                approaches = int(visits * rng.uniform(0.6, 0.95))
                dwell = rng.uniform(15, 90)
                picks = int(approaches * rng.uniform(0.10, 0.45))
                returns = int(picks * rng.uniform(0.05, 0.20))
                empty_min = rng.randint(0, 25) if rng.random() < 0.18 else 0
                ShelfEngagement.objects.update_or_create(
                    store=store, date=d, zone_id=z['id'],
                    defaults={
                        'zone_name': z['name'],
                        'approaches': approaches,
                        'avg_dwell_seconds': round(dwell, 1),
                        'pick_events': picks,
                        'return_events': returns,
                        'empty_shelf_detected_minutes': empty_min,
                        'is_promotional': z.get('type') == 'promo',
                    },
                )

            # Conversion + category sales
            txns = int(daily_total * rng.uniform(0.10, 0.28))
            avg_bill = round(rng.uniform(180, 920), 2)
            revenue = Decimal(txns) * Decimal(avg_bill)
            conv_rate = round(100 * txns / max(1, daily_total), 2)
            best_h = max(hourly, key=hourly.get)
            ConversionDaily.objects.update_or_create(
                store=store, date=d,
                defaults={
                    'visitors': daily_total,
                    'transactions': txns,
                    'revenue': revenue,
                    'avg_bill_value': Decimal(avg_bill),
                    'conversion_rate': conv_rate,
                    'best_hour': best_h,
                    'best_hour_conversion': round(100 * hourly[best_h] / max(1, daily_total), 2),
                },
            )

            cat_split = defaultdict(int)
            for _ in range(txns):
                cat = rng.choice(categories)
                cat_split[cat] += 1
            for cat, n in cat_split.items():
                cat_rev = Decimal(n) * Decimal(round(rng.uniform(150, 700), 2))
                CategorySales.objects.update_or_create(
                    store=store, date=d, category=cat,
                    defaults={'transactions': n, 'revenue': cat_rev},
                )

            # Queue snapshots (per hour)
            for h, v in hourly.items():
                queue_len = max(0, round(v * rng.uniform(0.05, 0.22), 1))
                wait = round(queue_len * rng.uniform(20, 55), 1)
                util = round(min(100, 30 + v * 0.4 + rng.uniform(-5, 10)), 1)
                abandons = int(queue_len * rng.uniform(0.0, 0.6))
                QueueSnapshot.objects.update_or_create(
                    store=store, date=d, hour=h, counter='Counter-1',
                    defaults={
                        'queue_length': queue_len,
                        'avg_wait_seconds': wait,
                        'utilization_pct': util,
                        'abandonment_events': abandons,
                    },
                )

            # Staff coverage
            for h, v in hourly.items():
                staff_present = max(2, int(v / 35) + rng.randint(-1, 1))
                covered = staff_present >= 2
                wait = round(rng.uniform(15, 90), 1)
                StaffCoverage.objects.update_or_create(
                    store=store, date=d, hour=h,
                    defaults={
                        'staff_present': staff_present,
                        'service_zone_covered': covered,
                        'avg_service_wait_seconds': wait,
                    },
                )

            # Demographics — aggregate age bands only
            young = int(daily_total * rng.uniform(0.18, 0.32))
            adult = int(daily_total * rng.uniform(0.45, 0.62))
            senior = max(0, daily_total - young - adult)
            DemographicSnapshot.objects.update_or_create(
                store=store, date=d,
                defaults={
                    'age_young': young,
                    'age_adult': adult,
                    'age_senior': senior,
                    'total': daily_total,
                },
            )

        # Footfall events — sample last 3 days only (to keep DB small)
        today = date.today()
        for d in [today - timedelta(days=i) for i in range(2, -1, -1)]:
            dow = d.weekday()
            hourly, _ = _hourly_visitors(base_daily, dow, dow >= 5)
            for h, v in hourly.items():
                ts = datetime.combine(d, time(h, rng.randint(0, 59)))
                ts = timezone.make_aware(ts, timezone.get_default_timezone())
                for i in range(min(v, 30)):  # cap raw events
                    direction = 'entry' if i % 2 == 0 else 'exit'
                    FootfallEvent.objects.create(
                        store=store,
                        direction=direction,
                        timestamp=ts + timedelta(seconds=rng.randint(0, 3000)),
                        visitor_token=f'vt_{rng.randint(1, 1500):04d}',
                        is_staff=(i % 17 == 0),
                    )

        # Alerts — fire a few from alert rules
        _seed_alert_events(store, rng)


def _seed_alert_events(store, rng):
    today = date.today()
    last_conv = ConversionDaily.objects.filter(store=store).order_by('-date').first()
    last_queue = QueueSnapshot.objects.filter(store=store).order_by('-date').first()
    last_foot = FootfallDaily.objects.filter(store=store).order_by('-date').first()

    for rule in AlertRule.objects.filter(store=store, enabled=True):
        # Fire a couple of recent events per rule, probabilistically
        for back in range(0, 5):
            if rng.random() < 0.18:
                AlertEvent.objects.create(
                    rule=rule, store=store,
                    triggered_at=timezone.now() - timedelta(days=back, hours=rng.randint(0, 12)),
                    severity=rule.severity,
                    title=rule.name,
                    message=f'{rule.name} triggered for {store.name}. Threshold: {rule.condition}',
                )


def create_demo_organization():
    """Create a demo org, plan, user, store, cameras, then seed data."""

    plan, _ = SubscriptionPlan.objects.get_or_create(
        slug='business',
        defaults={
            'name': 'Business',
            'price_inr_monthly': 2499,
            'camera_min': 3,
            'camera_max': 5,
            'max_stores': 1,
            'features': 'Footfall Analytics,Movement & Behaviour,Heatmaps,Shelf Intelligence,Conversion,Queue & Checkout,Staff Operations,Demographics,AI Assistant,Smart Alerts',
            'is_popular': True,
            'sort_order': 2,
        },
    )

    SubscriptionPlan.objects.get_or_create(
        slug='starter', defaults={
            'name': 'Starter', 'price_inr_monthly': 999,
            'camera_min': 1, 'camera_max': 2, 'max_stores': 1,
            'features': 'Footfall Analytics,Heatmaps,Smart Alerts',
            'sort_order': 1,
        })
    SubscriptionPlan.objects.get_or_create(
        slug='professional', defaults={
            'name': 'Professional', 'price_inr_monthly': 5999,
            'camera_min': 6, 'camera_max': 15, 'max_stores': 3,
            'features': 'All Business features,AI Assistant,POS Integration,Multi-store Analytics,Custom Reporting',
            'sort_order': 3,
        })
    SubscriptionPlan.objects.get_or_create(
        slug='enterprise', defaults={
            'name': 'Enterprise', 'price_inr_monthly': 0,
            'camera_min': 16, 'camera_max': 50, 'max_stores': 50,
            'features': 'All Professional features,White-label,Franchise Analytics,Dedicated Support,SLA',
            'sort_order': 4,
        })

    org, created = Organization.objects.get_or_create(
        slug='metro-mart',
        defaults={
            'name': 'Metro Mart Demo',
            'industry': 'supermarket',
            'contact_email': 'owner@metromart.example',
            'phone': '+91 90000 00000',
            'subscription_plan': plan,
            'subscription_status': 'active',
            'subscription_started_at': timezone.now() - timedelta(days=120),
            'api_key': 'rv_demo_api_key_metromart_0001',
            'is_active': True,
        },
    )

    if not User.objects.filter(username='demo').exists():
        User.objects.create_user(
            username='demo',
            email='demo@retailvision.ai',
            password='demo1234',
            organization=org,
            role='owner',
            first_name='Demo',
            last_name='Owner',
        )

    store, _ = Store.objects.get_or_create(
        organization=org, code='BLR-01',
        defaults={
            'name': 'Metro Mart — Indiranagar',
            'address_line': '100 Feet Road, Indiranagar',
            'city': 'Bengaluru',
            'state': 'Karnataka',
            'country': 'India',
            'opening_time': time(9, 0),
            'closing_time': time(21, 0),
            'area_sqft': 3200,
            'zones': DEFAULT_ZONES,
        },
    )

    cam_specs = [
        ('CAM-ENT', 'Main entrance'),
        ('CAM-GRC', 'Grocery aisle'),
        ('CAM-PROD', 'Produce section'),
        ('CAM-QUE', 'Checkout counter'),
        ('CAM-PROMO', 'Promo display'),
    ]
    for name, loc in cam_specs:
        Camera.objects.get_or_create(
            store=store, name=name,
            defaults={
                'location': loc,
                'rtsp_url': f'rtsp://edge.local/{store.code}/{name.lower()}',
                'resolution': '1080p',
                'fps': 15,
                'status': 'online' if name != 'CAM-PROMO' else 'maintenance',
                'last_heartbeat': timezone.now() - timedelta(minutes=5),
            },
        )

    POSIntegration.objects.get_or_create(
        store=store,
        defaults={'provider': 'Generic POS', 'is_connected': True, 'last_sync_at': timezone.now() - timedelta(minutes=10)},
    )

    # Alert rules
    _ensure_alert_rules(store)

    # Seed analytics
    generate_demo_data(days=30)


def _ensure_alert_rules(store):
    rules = [
        ('High footfall spike', 'footfall_gt', 'visitors > 600', 'warning'),
        ('Queue congestion', 'queue_gt', 'queue_length > 6', 'warning'),
        ('Low shelf engagement', 'engagement_lt', 'approaches < 30', 'info'),
        ('Store nearing capacity', 'occupancy_gt', 'occupancy > 80', 'warning'),
        ('Camera offline', 'camera_offline', 'status == offline', 'critical'),
        ('Low staff coverage', 'staff_lt', 'staff < 2', 'warning'),
        ('Low conversion', 'conversion_lt', 'conversion_rate < 12', 'warning'),
    ]
    for name, code, cond, sev in rules:
        AlertRule.objects.get_or_create(
            store=store, code=code,
            defaults={
                'name': name,
                'condition': cond,
                'severity': sev,
                'channel_dashboard': True,
                'channel_email': sev in ('warning', 'critical'),
                'channel_whatsapp': sev == 'critical',
                'enabled': True,
            },
        )
