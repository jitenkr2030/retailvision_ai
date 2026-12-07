"""
AI Business Intelligence Assistant (module I).

A natural-language query interface that answers shopkeeper questions
using actual camera analytics + connected business data — not invented
explanations.

Architecture:
    - Intent classifier:   maps free-text question to an analytics query
    - Query layer:         fetches real data from analytics models
    - Answer composer:     builds a plain-English answer with numbers

For production this layer would be backed by an LLM with a tool-calling
interface that has access to these same analytics query functions, so it
can answer open-ended questions while staying grounded in real data.
"""

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import List

from django.db.models import Avg, Count, Sum
from django.utils import timezone

from core.models import Store
from analytics.models import (
    FootfallDaily, FootfallHourly, ZoneDwell, ShelfEngagement,
    ConversionDaily, QueueSnapshot, StaffCoverage, CategorySales,
)


@dataclass
class Answer:
    text: str
    intent: str
    data: dict = field(default_factory=dict)
    suggestions: List[str] = field(default_factory=list)


# ------------------------- intent patterns -------------------------

INTENT_PATTERNS = [
    ('compare_periods', r'(compare|this month|last month|vs|versus|previous|week over week|month over month|month.*last)'),
    ('today_summary',  r'(today|summary|overview|snapshot|how.*doing|daily report)'),
    ('busiest_hours',  r'(busiest|peak|busy).*(hour|time|when)|when.*busy|peak.*(hour|time)'),
    ('dead_zones',     r'(least|low|dead|unused|underperform|empty).*(zone|area|display|shelf|attention)|which.*least'),
    ('low_conversion', r'(conversion|conversion rate|sales.*low|why.*conversion|footfall.*high.*sales.*low)'),
    ('staff_schedule', r'(staff|checkout|counter|cashier).*(schedule|when|more|allocate|additional|need)|when.*checkout staff'),
    ('promo_engagement', r'(promo|promotional|display).*(engagement|attention|perform|engage|traffic|popular)'),
    ('sales_by_category', r'(category|categories|best.*selling|top.*selling|sell.*most|which.*category)'),
    ('queue_congestion', r'(queue|checkout|waiting|wait|congestion|line)'),
    ('footfall_trend', r'(footfall|visitors?|traffic|walk[\s-]?ins?|crowd).*(trend|last|week|yesterday|today|change)'),
]

SUGGESTIONS = [
    'Why did sales decrease yesterday?',
    'What were my busiest hours this week?',
    'Which store areas received the least customer attention?',
    'Why is footfall high but conversion low?',
    'When should I schedule additional checkout staff?',
    'Which promotional display received more engagement?',
    'Compare this month customer traffic with last month.',
    'Show me today summary',
]


def classify_intent(question: str) -> str:
    q = question.lower().strip()
    for intent, pattern in INTENT_PATTERNS:
        if re.search(pattern, q):
            return intent
    # Fallback heuristics
    if 'sale' in q or 'revenue' in q:
        return 'sales_by_category'
    if 'heat' in q:
        return 'dead_zones'
    return 'today_summary'


# ------------------------- query layer -------------------------

def _last_n_days(store, n):
    end = date.today()
    start = end - timedelta(days=n - 1)
    return start, end


def _q_footfall_trend(store):
    start, end = _last_n_days(store, 14)
    rows = list(FootfallDaily.objects.filter(store=store, date__gte=start, date__lte=end).order_by('date'))
    if not rows:
        return Answer('No footfall data available yet for the selected period.', 'footfall_trend')
    last7 = rows[-7:]
    prev7 = rows[-14:-7] if len(rows) >= 14 else rows[:-7]
    s_last = sum(r.total_visitors for r in last7)
    s_prev = sum(r.total_visitors for r in prev7) if prev7 else None
    pct = round(100 * (s_last - s_prev) / s_prev, 1) if s_prev else None
    peak_day = max(rows, key=lambda r: r.total_visitors)
    text = (
        f'Over the last 7 days, {store.name} received {s_last:,} visitors '
        f'(average {s_last // 7:,}/day). '
    )
    if pct is not None:
        direction = 'up' if pct >= 0 else 'down'
        text += f'That is {direction} {abs(pct)}% versus the previous 7 days ({s_prev:,} visitors). '
    text += f'The busiest day was {peak_day.date} with {peak_day.total_visitors:,} visitors.'
    return Answer(text, 'footfall_trend',
                  data={'last7': s_last, 'prev7': s_prev, 'pct_change': pct, 'peak_day': str(peak_day.date)},
                  suggestions=['What were my busiest hours this week?', 'Compare this month customer traffic with last month.'])


def _q_busiest_hours(store):
    start, end = _last_n_days(store, 7)
    rows = list(FootfallHourly.objects.filter(store=store, date__gte=start, date__lte=end).values('hour').annotate(total=Sum('visitors')).order_by('-total'))
    if not rows:
        return Answer('No hourly footfall data available.', 'busiest_hours')
    top = rows[:3]
    hours_str = ', '.join(f'{r["hour"]:02d}:00 ({r["total"]} visitors)' for r in top)
    text = f'Your busiest hours over the last 7 days were: {hours_str}. Consider scheduling additional checkout staff and floor coverage during these windows.'
    return Answer(text, 'busiest_hours',
                  data={'top_hours': top},
                  suggestions=['When should I schedule additional checkout staff?', 'Show me today summary'])


def _q_dead_zones(store):
    start, end = _last_n_days(store, 7)
    rows = list(ZoneDwell.objects.filter(store=store, date__gte=start, date__lte=end).values('zone_name').annotate(
        visits=Sum('visits'), avg_dwell=Avg('avg_dwell_seconds'),
    ).order_by('visits'))
    if not rows:
        return Answer('No zone engagement data available.', 'dead_zones')
    bottom = rows[:3]
    parts = '; '.join(f'{r["zone_name"]} ({r["visits"]} visits, avg {r["avg_dwell"]:.0f}s dwell)' for r in bottom)
    text = f'Areas receiving the least customer attention this week: {parts}. Consider repositioning displays, refreshing signage, or relocating slow-moving stock to higher-traffic aisles.'
    return Answer(text, 'dead_zones',
                  data={'dead_zones': bottom},
                  suggestions=['Which promotional display received more engagement?', 'Why is footfall high but conversion low?'])


def _q_low_conversion(store):
    start, end = _last_n_days(store, 7)
    convs = list(ConversionDaily.objects.filter(store=store, date__gte=start, date__lte=end).order_by('date'))
    if not convs:
        return Answer('No conversion data available.', 'low_conversion')
    avg_conv = sum(c.conversion_rate for c in convs) / len(convs)
    worst = min(convs, key=lambda c: c.conversion_rate)
    # Check for queue congestion on the worst day
    queue_avg = QueueSnapshot.objects.filter(store=store, date=worst.date).aggregate(avg=Avg('queue_length'))['avg'] or 0
    staff_avg = StaffCoverage.objects.filter(store=store, date=worst.date).aggregate(avg=Avg('staff_present'))['avg'] or 0
    text = (
        f'Footfall has been healthy — average {sum(c.visitors for c in convs)//len(convs):,}/day — '
        f'but average conversion this week is {avg_conv:.1f}% (target typically 15-20%). '
        f'The weakest day was {worst.date} ({worst.conversion_rate}% on {worst.visitors} visitors). '
    )
    reasons = []
    if queue_avg > 4:
        reasons.append(f'queue congestion (avg queue length {queue_avg:.1f} that day)')
    if staff_avg < 3:
        reasons.append(f'low staff coverage (avg {staff_avg:.1f} staff present)')
    if reasons:
        text += 'Likely contributing factors: ' + ', '.join(reasons) + '. '
    text += 'Recommendation: add a checkout counter during evening peak hours and verify high-traffic shelf zones are stocked.'
    return Answer(text, 'low_conversion',
                  data={'avg_conv': round(avg_conv, 2), 'worst_day': str(worst.date)},
                  suggestions=['When should I schedule additional checkout staff?', 'Which store areas received the least customer attention?'])


def _q_staff_schedule(store):
    start, end = _last_n_days(store, 7)
    # Footfall by hour
    rows = list(FootfallHourly.objects.filter(store=store, date__gte=start, date__lte=end).values('hour').annotate(
        visitors=Sum('visitors'),
    ).order_by('hour'))
    # Queue by hour (separate query — queue_length lives on QueueSnapshot, not FootfallHourly)
    queue_by_hour = dict(QueueSnapshot.objects.filter(store=store, date__gte=start, date__lte=end).values('hour').annotate(
        avg_q=Avg('queue_length'), avg_wait=Avg('avg_wait_seconds'),
    ).values_list('hour', 'avg_q'))
    if not rows:
        return Answer('No data to recommend staff scheduling.', 'staff_schedule')
    overload = [(r['hour'], r['visitors'], queue_by_hour.get(r['hour'], 0)) for r in rows if queue_by_hour.get(r['hour'], 0) > 4]
    overload.sort(key=lambda x: -x[2])
    text = 'Based on the last 7 days, schedule additional checkout staff during: '
    text += ', '.join(f'{h:02d}:00–{h+1:02d}:00' for h, _, _ in overload[:3]) if overload else 'no consistently overloaded hours detected — current staffing appears sufficient'
    text += '. '
    if overload:
        worst_h, worst_v, worst_q = overload[0]
        text += f'Peak pressure at {worst_h:02d}:00 with {worst_v} visitors and average queue length {worst_q:.1f}.'
    else:
        # Provide a fallback recommendation based on visitor volume alone
        top_hours = sorted(rows, key=lambda r: -r['visitors'])[:2]
        if top_hours:
            text += 'Highest-traffic hours are ' + ', '.join(f"{r['hour']:02d}:00 ({r['visitors']} visitors)" for r in top_hours) + ' — ensure adequate floor coverage during these windows.'
    return Answer(text, 'staff_schedule', data={'overload_hours': overload[:3]},
                  suggestions=['Which store areas received the least customer attention?', 'Why is footfall high but conversion low?'])


def _q_promo_engagement(store):
    start, end = _last_n_days(store, 14)
    promos = list(ShelfEngagement.objects.filter(store=store, is_promotional=True, date__gte=start).values('zone_name').annotate(
        approaches=Sum('approaches'), picks=Sum('pick_events'),
    ).order_by('-approaches'))
    if not promos:
        return Answer('No promotional display engagement data available for the last 14 days.', 'promo_engagement')
    best = promos[0]
    text = (
        f'Over the last 14 days, your best-performing promotional display was "{best["zone_name"]}" '
        f'with {best["approaches"]} customer approaches and {best["picks"]} pick events. '
    )
    if len(promos) > 1:
        worst = promos[-1]
        text += f'Conversely, "{worst["zone_name"]}" received only {worst["approaches"]} approaches — consider repositioning it nearer the entrance or main aisle.'
    return Answer(text, 'promo_engagement', data={'promos': promos},
                  suggestions=['Which store areas received the least customer attention?', 'Compare this month customer traffic with last month.'])


def _q_sales_by_category(store):
    start, end = _last_n_days(store, 14)
    cats = list(CategorySales.objects.filter(store=store, date__gte=start).values('category').annotate(
        revenue=Sum('revenue'), transactions=Sum('transactions'),
    ).order_by('-revenue'))
    if not cats:
        return Answer('No category sales data available.', 'sales_by_category')
    top3 = cats[:3]
    text = 'Top-selling categories by revenue over the last 14 days: ' + '; '.join(
        f'{c["category"]} (₹{int(c["revenue"]):,}, {c["transactions"]} txns)' for c in top3
    ) + '.'
    return Answer(text, 'sales_by_category', data={'top_categories': top3},
                  suggestions=['Why is footfall high but conversion low?', 'Show me today summary'])


def _q_queue_congestion(store):
    start, end = _last_n_days(store, 7)
    rows = list(QueueSnapshot.objects.filter(store=store, date__gte=start).values('hour').annotate(
        avg_len=Avg('queue_length'), avg_wait=Avg('avg_wait_seconds'),
        abandons=Sum('abandonment_events'),
    ).order_by('-avg_len'))
    if not rows:
        return Answer('No queue data available.', 'queue_congestion')
    worst = rows[0]
    text = (
        f'Worst checkout congestion in the last 7 days was around {worst["hour"]:02d}:00 '
        f'(avg queue length {worst["avg_len"]:.1f}, avg wait {worst["avg_wait"]:.0f}s, '
        f'{worst["abandons"]} abandonment events). Consider opening a second counter during that window.'
    )
    return Answer(text, 'queue_congestion', data={'worst_hour': worst},
                  suggestions=['When should I schedule additional checkout staff?', 'Why is footfall high but conversion low?'])


def _q_today_summary(store):
    today = date.today()
    foot = FootfallDaily.objects.filter(store=store, date=today).first()
    if not foot:
        # fallback to latest
        foot = FootfallDaily.objects.filter(store=store).order_by('-date').first()
    conv = ConversionDaily.objects.filter(store=store, date=today).first() or ConversionDaily.objects.filter(store=store).order_by('-date').first()
    if not foot or not conv:
        return Answer('No data available yet for today.', 'today_summary')
    text = (
        f'Today at {store.name}: {foot.total_visitors:,} visitors '
        f'(avg visit {foot.avg_visit_minutes:.0f} min, peak at {foot.peak_hour:02d}:00). '
        f'{conv.transactions} transactions, conversion {conv.conversion_rate:.1f}%, '
        f'revenue ₹{int(conv.revenue):,} (avg bill ₹{int(conv.avg_bill_value):,}).'
    )
    if conv.conversion_rate < 12:
        text += ' Conversion is below the 12% threshold — investigate queue and staff coverage.'
    return Answer(text, 'today_summary',
                  data={'visitors': foot.total_visitors, 'transactions': conv.transactions, 'conversion': conv.conversion_rate},
                  suggestions=['Why is footfall high but conversion low?', 'What were my busiest hours this week?'])


def _q_compare_periods(store):
    rows = list(FootfallDaily.objects.filter(store=store).order_by('date'))
    if len(rows) < 14:
        return Answer('Not enough history yet to compare periods. Try again after a few more days of data.', 'compare_periods')
    this_month = [r for r in rows if r.date >= date.today().replace(day=1)]
    last_month_start = (date.today().replace(day=1) - timedelta(days=1)).replace(day=1)
    last_month = [r for r in rows if last_month_start <= r.date < date.today().replace(day=1)]
    s_this = sum(r.total_visitors for r in this_month)
    s_last = sum(r.total_visitors for r in last_month)
    if not s_last:
        return Answer(f'This month so far: {s_this:,} visitors. Not enough last-month data to compare yet.', 'compare_periods')
    pct = round(100 * (s_this - s_last) / s_last, 1)
    direction = 'up' if pct >= 0 else 'down'
    text = (
        f'This month so far: {s_this:,} visitors across {len(this_month)} days '
        f'(avg {s_this // max(1, len(this_month)):,}/day). '
        f'Last month over the same number of days: {s_last:,} visitors. '
        f'Traffic is {direction} {abs(pct)}% versus last month.'
    )
    return Answer(text, 'compare_periods',
                  data={'this_month': s_this, 'last_month': s_last, 'pct_change': pct},
                  suggestions=['What were my busiest hours this week?', 'Why is footfall high but conversion low?'])


HANDLERS = {
    'footfall_trend': _q_footfall_trend,
    'busiest_hours': _q_busiest_hours,
    'dead_zones': _q_dead_zones,
    'low_conversion': _q_low_conversion,
    'staff_schedule': _q_staff_schedule,
    'promo_engagement': _q_promo_engagement,
    'sales_by_category': _q_sales_by_category,
    'queue_congestion': _q_queue_congestion,
    'today_summary': _q_today_summary,
    'compare_periods': _q_compare_periods,
}


def answer_question(question: str, store: Store) -> Answer:
    intent = classify_intent(question)
    handler = HANDLERS.get(intent, _q_today_summary)
    return handler(store)


# Conversation history (simple in-memory, keyed by user)
HISTORY = {}


def remember(user_id, role, content):
    HISTORY.setdefault(user_id, []).append({'role': role, 'content': content, 'ts': timezone.now().isoformat()})
    HISTORY[user_id] = HISTORY[user_id][-12:]


def get_history(user_id):
    return HISTORY.get(user_id, [])
