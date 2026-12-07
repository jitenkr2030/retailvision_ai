"""Forecast views + URLs."""

from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Sum
from django.shortcuts import redirect, render

from analytics.models import FootfallDaily, ConversionDaily
from forecast.models import PredictiveForecast
from forecast.engine import ForecastEngine
from dashboard.views import _get_current_store


@login_required
def forecast_view(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start30 = today - timedelta(days=29)

    # Actual history for context
    foot_history = list(FootfallDaily.objects.filter(store=store, date__gte=start30).order_by('date'))
    foot_hist = {r.date: r.total_visitors for r in foot_history}
    conv_history = list(ConversionDaily.objects.filter(store=store, date__gte=start30).order_by('date'))
    rev_hist = {r.date: float(r.revenue) for r in conv_history}

    # Read forecasts
    forecasts = {
        'footfall': list(PredictiveForecast.objects.filter(store=store, metric='footfall', forecast_date__gte=today).order_by('forecast_date')),
        'revenue': list(PredictiveForecast.objects.filter(store=store, metric='revenue', forecast_date__gte=today).order_by('forecast_date')),
        'transactions': list(PredictiveForecast.objects.filter(store=store, metric='transactions', forecast_date__gte=today).order_by('forecast_date')),
        'conversion': list(PredictiveForecast.objects.filter(store=store, metric='conversion', forecast_date__gte=today).order_by('forecast_date')),
    }

    # Build zipped rows for the detail table
    forecast_rows = []
    for i, f in enumerate(forecasts['footfall']):
        rev = forecasts['revenue'][i].predicted_value if i < len(forecasts['revenue']) else 0
        txn = forecasts['transactions'][i].predicted_value if i < len(forecasts['transactions']) else 0
        conv = forecasts['conversion'][i].predicted_value if i < len(forecasts['conversion']) else 0
        forecast_rows.append({
            'date': f.forecast_date,
            'day_name': f.forecast_date.strftime('%A'),
            'footfall': f.predicted_value,
            'revenue': int(rev),
            'transactions': int(txn),
            'conversion': round(conv, 1),
        })

    ctx = {
        'store': store, 'module': 'forecast',
        'history_labels': [d.strftime('%d %b') for d in sorted(foot_hist.keys())][-14:],
        'history_footfall': [foot_hist[d] for d in sorted(foot_hist.keys())][-14:],
        'history_revenue': [int(rev_hist.get(d, 0)) for d in sorted(foot_hist.keys())][-14:],
        'forecast_labels_foot': [f.forecast_date.strftime('%d %b') for f in forecasts['footfall']],
        'forecast_footfall': [f.predicted_value for f in forecasts['footfall']],
        'forecast_lower': [f.lower_bound for f in forecasts['footfall']],
        'forecast_upper': [f.upper_bound for f in forecasts['footfall']],
        'forecast_labels_rev': [f.forecast_date.strftime('%d %b') for f in forecasts['revenue']],
        'forecast_revenue': [int(f.predicted_value) for f in forecasts['revenue']],
        'forecasts': forecasts,
        'forecast_rows': forecast_rows,
        'total_forecast_visitors_7d': int(sum(f.predicted_value for f in forecasts['footfall'])),
        'total_forecast_revenue_7d': int(sum(f.predicted_value for f in forecasts['revenue'])),
    }
    return render(request, 'forecast/forecast.html', ctx)


@login_required
def refresh(request):
    store = _get_current_store(request)
    if store:
        ForecastEngine(store).materialize_all(horizon_days=7)
    return redirect('forecast:forecast')
