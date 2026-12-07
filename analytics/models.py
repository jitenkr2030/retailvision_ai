"""
Analytics models for RetailVision AI.

These models store the events and aggregates that the on-premise AI edge
device would normally push to the cloud. In production the edge device
runs YOLO + ByteTrack on the camera streams and emits anonymized,
aggregated metrics (counts, dwell times, zone transitions, queue
estimates, etc.) — never raw video.

For this sandbox demo we synthesize realistic-looking historical data
through `analytics.seed.generate_demo_data()` so the dashboards render
with meaningful numbers.

Modules covered (matching the project spec):
  A. Customer Footfall Analytics     -> FootfallEvent, FootfallDaily
  B. Movement & Behaviour Analytics   -> MovementEvent, ZoneDwell
  C. AI Store Heatmaps                -> HeatmapSnapshot
  D. Product & Shelf Intelligence     -> ShelfEngagement
  E. Customer Conversion Intelligence -> ConversionDaily (links POS billing)
  F. Queue & Checkout Intelligence    -> QueueSnapshot
  G. Staff Performance & Operations   -> StaffCoverage
  H. Customer Demographic Analytics   -> DemographicSnapshot (aggregate only)
  I. AI Business Intelligence Assistant -> assistant app
  J. Smart Alerts & Notifications     -> alerts app
"""

from django.db import models
from core.models import Store, Camera


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


# ---------------------------------------------------------------- A. Footfall
class FootfallEvent(TimeStampedModel):
    """An anonymized entry / exit event at a store boundary.

    The edge device emits one row per detected crossing. `visitor_token`
    is an opaque hash (NOT a faceprint) used purely to estimate new vs.
    repeat anonymous visit patterns where technically feasible.
    """

    class Direction(models.TextChoices):
        ENTRY = 'entry', 'Entry'
        EXIT = 'exit', 'Exit'

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='footfall_events')
    camera = models.ForeignKey(Camera, on_delete=models.SET_NULL, null=True, blank=True)
    direction = models.CharField(max_length=10, choices=Direction.choices)
    timestamp = models.DateTimeField(db_index=True)
    visitor_token = models.CharField(max_length=40, blank=True, db_index=True)
    is_staff = models.BooleanField(default=False)


class FootfallDaily(TimeStampedModel):
    """Daily rolled-up footfall for fast dashboard reads."""

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='footfall_daily')
    date = models.DateField(db_index=True)
    total_visitors = models.PositiveIntegerField(default=0)
    new_visitors = models.PositiveIntegerField(default=0)
    repeat_visitors = models.PositiveIntegerField(default=0)
    staff_count = models.PositiveIntegerField(default=0)
    avg_visit_minutes = models.FloatField(default=0)
    peak_hour = models.PositiveIntegerField(default=0)
    peak_hour_visitors = models.PositiveIntegerField(default=0)
    weekend = models.BooleanField(default=False)

    class Meta:
        unique_together = [('store', 'date')]
        ordering = ['-date']


class FootfallHourly(TimeStampedModel):
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='footfall_hourly')
    date = models.DateField(db_index=True)
    hour = models.PositiveIntegerField()
    visitors = models.PositiveIntegerField(default=0)
    entries = models.PositiveIntegerField(default=0)
    exits = models.PositiveIntegerField(default=0)
    occupancy = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [('store', 'date', 'hour')]
        ordering = ['date', 'hour']


# ---------------------------------------------------------------- B. Movement
class MovementEvent(TimeStampedModel):
    """A zone transition: visitor entered / left a configured zone."""

    class Action(models.TextChoices):
        ENTER = 'enter', 'Enter'
        LEAVE = 'leave', 'Leave'

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='movement_events')
    zone_id = models.CharField(max_length=20)
    visitor_token = models.CharField(max_length=40, blank=True)
    action = models.CharField(max_length=10, choices=Action.choices)
    timestamp = models.DateTimeField(db_index=True)


class ZoneDwell(TimeStampedModel):
    """Aggregated dwell time per zone per day."""

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='zone_dwell')
    date = models.DateField(db_index=True)
    zone_id = models.CharField(max_length=20)
    zone_name = models.CharField(max_length=80, blank=True)
    visits = models.PositiveIntegerField(default=0)
    avg_dwell_seconds = models.FloatField(default=0)
    total_dwell_seconds = models.FloatField(default=0)

    class Meta:
        unique_together = [('store', 'date', 'zone_id')]
        ordering = ['-date']


# ---------------------------------------------------------------- C. Heatmaps
class HeatmapSnapshot(TimeStampedModel):
    """A heatmap matrix rendered for a date range.

    `matrix` is a list-of-lists of intensity values (0..1) representing
    traffic intensity across a coarse grid mapped onto the store floor.
    Rendered client-side with a color scale.
    """

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='heatmaps')
    date = models.DateField(db_index=True)
    grid_rows = models.PositiveIntegerField(default=12)
    grid_cols = models.PositiveIntegerField(default=16)
    matrix = models.JSONField(default=list)
    top_zones = models.JSONField(default=list, blank=True)
    dead_zones = models.JSONField(default=list, blank=True)

    class Meta:
        unique_together = [('store', 'date')]


# ---------------------------------------------------------------- D. Shelf / Product
class ShelfEngagement(TimeStampedModel):
    """Engagement metrics per shelf / display zone per day."""

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='shelf_engagement')
    date = models.DateField(db_index=True)
    zone_id = models.CharField(max_length=20)
    zone_name = models.CharField(max_length=120, blank=True)
    approaches = models.PositiveIntegerField(default=0)
    avg_dwell_seconds = models.FloatField(default=0)
    pick_events = models.PositiveIntegerField(default=0, help_text='Picking-up events, when camera view permits.')
    return_events = models.PositiveIntegerField(default=0)
    empty_shelf_detected_minutes = models.PositiveIntegerField(default=0)
    is_promotional = models.BooleanField(default=False)

    class Meta:
        unique_together = [('store', 'date', 'zone_id')]
        ordering = ['-date']


# ---------------------------------------------------------------- E. Conversion
class ConversionDaily(TimeStampedModel):
    """Daily conversion funnel linking footfall to POS transactions."""

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='conversion_daily')
    date = models.DateField(db_index=True)
    visitors = models.PositiveIntegerField(default=0)
    transactions = models.PositiveIntegerField(default=0)
    revenue = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    avg_bill_value = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    conversion_rate = models.FloatField(default=0)
    best_hour = models.PositiveIntegerField(default=0)
    best_hour_conversion = models.FloatField(default=0)

    class Meta:
        unique_together = [('store', 'date')]
        ordering = ['-date']


class CategorySales(TimeStampedModel):
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='category_sales')
    date = models.DateField(db_index=True)
    category = models.CharField(max_length=60)
    transactions = models.PositiveIntegerField(default=0)
    revenue = models.DecimalField(max_digits=12, decimal_places=2, default=0)

    class Meta:
        unique_together = [('store', 'date', 'category')]
        ordering = ['-date', '-revenue']


# ---------------------------------------------------------------- F. Queue
class QueueSnapshot(TimeStampedModel):
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='queue_snapshots')
    date = models.DateField(db_index=True)
    hour = models.PositiveIntegerField()
    counter = models.CharField(max_length=40, default='Counter-1')
    queue_length = models.FloatField(default=0)
    avg_wait_seconds = models.FloatField(default=0)
    utilization_pct = models.FloatField(default=0)
    abandonment_events = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['-date', 'hour']


# ---------------------------------------------------------------- G. Staff
class StaffCoverage(TimeStampedModel):
    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='staff_coverage')
    date = models.DateField(db_index=True)
    hour = models.PositiveIntegerField()
    staff_present = models.PositiveIntegerField(default=0)
    service_zone_covered = models.BooleanField(default=True)
    avg_service_wait_seconds = models.FloatField(default=0)

    class Meta:
        ordering = ['-date', 'hour']


# ---------------------------------------------------------------- H. Demographics
class DemographicSnapshot(TimeStampedModel):
    """Aggregate, privacy-safe demographic estimates per day.

    Excludes facial recognition, identity matching, sensitive attribute
    inference and emotion detection — only broad optional age-band
    estimates at aggregate level, per the project spec.
    """

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='demographics')
    date = models.DateField(db_index=True)
    age_young = models.PositiveIntegerField(default=0, help_text='~18-25 estimate')
    age_adult = models.PositiveIntegerField(default=0, help_text='~26-45 estimate')
    age_senior = models.PositiveIntegerField(default=0, help_text='~46+ estimate')
    total = models.PositiveIntegerField(default=0)

    class Meta:
        unique_together = [('store', 'date')]
        ordering = ['-date']
