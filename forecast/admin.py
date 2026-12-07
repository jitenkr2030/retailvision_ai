from django.contrib import admin
from .models import PredictiveForecast


@admin.register(PredictiveForecast)
class PredictiveForecastAdmin(admin.ModelAdmin):
    list_display = ('store', 'metric', 'forecast_date', 'predicted_value', 'confidence', 'model_version')
    list_filter = ('metric', 'model_version')
