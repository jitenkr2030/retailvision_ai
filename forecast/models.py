"""
Forecast app — predictive analytics module.

Generates 7-day forecasts for daily footfall and revenue using a
seasonal naive + day-of-week average ensemble. Production would swap
this for Prophet / a small LSTM — the model is pluggable behind
`ForecastEngine.forecast()`.

The forecast is materialized into the PredictiveForecast table so the
dashboard can read it cheaply. A Celery beat task would refresh this
nightly; here we expose a management command and a manual "refresh"
button on the forecast page.
"""

from django.db import models
from django.utils import timezone
from core.models import Store
from analytics.models import FootfallDaily, ConversionDaily


class PredictiveForecast(models.Model):
    """A materialized forecast for one metric on one date."""

    class Metric(models.TextChoices):
        FOOTFALL = 'footfall', 'Footfall visitors'
        REVENUE = 'revenue', 'Revenue'
        TRANSACTIONS = 'transactions', 'Transactions'
        CONVERSION = 'conversion', 'Conversion %'

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='forecasts')
    metric = models.CharField(max_length=20, choices=Metric.choices)
    forecast_date = models.DateField(db_index=True)
    predicted_value = models.FloatField()
    lower_bound = models.FloatField(default=0)
    upper_bound = models.FloatField(default=0)
    confidence = models.FloatField(default=0)
    generated_at = models.DateTimeField(default=timezone.now)
    model_version = models.CharField(max_length=20, default='dowa_v1')

    class Meta:
        unique_together = [('store', 'metric', 'forecast_date')]
        ordering = ['forecast_date']
