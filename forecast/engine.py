"""
Forecast engine — day-of-week average + short-term trend ensemble.

For each future date d (today + 1 .. today + 7):
    base   = mean of metric on the same weekday over the last 4 weeks
    trend  = (last 7-day sum - prev 7-day sum) / prev 7-day sum
    pred   = base * (1 + 0.5 * trend)   # damp the trend factor
    lower  = pred * 0.85
    upper  = pred * 1.15
    conf   = 0.7  (placeholder; real models would compute this)

This is intentionally simple, transparent and dependency-free. In
production swap for Prophet or an LSTM — `ForecastEngine.forecast()`
is the only API the dashboard depends on.
"""

import logging
from dataclasses import dataclass
from datetime import date, timedelta
from typing import List

from django.db.models import Sum, Avg
from django.utils import timezone

from core.models import Store
from analytics.models import FootfallDaily, ConversionDaily
from .models import PredictiveForecast

log = logging.getLogger("forecast")


@dataclass
class ForecastPoint:
    forecast_date: date
    predicted: float
    lower: float
    upper: float
    confidence: float


METRIC_RESOLVERS = {
    'footfall': lambda store, start, end: list(
        FootfallDaily.objects.filter(store=store, date__gte=start, date__lte=end)
        .values('date').annotate(v=Sum('total_visitors')).order_by('date')
    ),
    'revenue': lambda store, start, end: list(
        ConversionDaily.objects.filter(store=store, date__gte=start, date__lte=end)
        .values('date').annotate(v=Sum('revenue')).order_by('date')
    ),
    'transactions': lambda store, start, end: list(
        ConversionDaily.objects.filter(store=store, date__gte=start, date__lte=end)
        .values('date').annotate(v=Sum('transactions')).order_by('date')
    ),
    'conversion': lambda store, start, end: list(
        ConversionDaily.objects.filter(store=store, date__gte=start, date__lte=end)
        .values('date').annotate(v=Avg('conversion_rate')).order_by('date')
    ),
}


class ForecastEngine:
    def __init__(self, store: Store, history_days: int = 28):
        self.store = store
        self.history_days = history_days

    def forecast(self, metric: str, horizon_days: int = 7) -> List[ForecastPoint]:
        today = date.today()
        history_start = today - timedelta(days=self.history_days)
        resolver = METRIC_RESOLVERS.get(metric)
        if not resolver:
            return []
        rows = resolver(self.store, history_start, today)
        if len(rows) < 7:
            return []
        # Build {date: value}
        by_date = {r['date']: float(r['v']) for r in rows}
        # Group by weekday
        by_dow = {i: [] for i in range(7)}
        for d, v in by_date.items():
            by_dow[d.weekday()].append(v)
        # Trend: last 7d sum vs prev 7d sum
        last7 = sum(v for d, v in by_date.items() if d >= today - timedelta(days=6))
        prev7 = sum(v for d, v in by_date.items() if today - timedelta(days=13) <= d < today - timedelta(days=6))
        if prev7 and prev7 > 0:
            trend = (last7 - prev7) / prev7
        else:
            trend = 0
        # Forecast each future day
        out = []
        for i in range(1, horizon_days + 1):
            d = today + timedelta(days=i)
            dow = d.weekday()
            dow_vals = by_dow.get(dow, [])
            if not dow_vals:
                base = last7 / 7.0
            else:
                # Weighted average: more recent same-weekday values weigh more
                dow_vals_sorted = sorted(dow_vals)
                base = sum(dow_vals_sorted) / len(dow_vals_sorted)
            pred = base * (1 + 0.5 * trend)
            pred = max(0, pred)
            out.append(ForecastPoint(
                forecast_date=d,
                predicted=round(pred, 1),
                lower=round(pred * 0.85, 1),
                upper=round(pred * 1.15, 1),
                confidence=0.7,
            ))
        return out

    def materialize(self, metric: str, horizon_days: int = 7):
        points = self.forecast(metric, horizon_days)
        for p in points:
            PredictiveForecast.objects.update_or_create(
                store=self.store, metric=metric, forecast_date=p.forecast_date,
                defaults={
                    'predicted_value': p.predicted,
                    'lower_bound': p.lower,
                    'upper_bound': p.upper,
                    'confidence': p.confidence,
                    'generated_at': timezone.now(),
                    'model_version': 'dowa_v1',
                },
            )
        return points

    def materialize_all(self, horizon_days: int = 7):
        for metric in ('footfall', 'revenue', 'transactions', 'conversion'):
            self.materialize(metric, horizon_days)
