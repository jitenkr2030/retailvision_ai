"""
Core models for RetailVision AI — multi-tenant SaaS structure.

Hierarchy:
    Organization (Tenant)
      └── Stores (one or many)
            └── Cameras (one or many)
    User  ── belongs to ──>  Organization (TenantProfile)
    SubscriptionPlan  ── plans offered ──>  Organization.subscription

In production each Organization is a separate SaaS customer (a retailer).
The on-premise AI edge device (see architecture) would push anonymized
events to the cloud API under the Organization's API key; those events
populate the analytics models defined in the `analytics` app.
"""

from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone
from django.utils.translation import gettext_lazy as _


class Organization(models.Model):
    """A SaaS tenant — one retailer or retail chain."""

    class Industry(models.TextChoices):
        SUPERMARKET = 'supermarket', _('Supermarket & Grocery')
        FASHION = 'fashion', _('Fashion & Apparel')
        ELECTRONICS = 'electronics', _('Electronics')
        PHARMACY = 'pharmacy', _('Pharmacy')
        MALL = 'mall', _('Shopping Mall')
        RESTAURANT = 'restaurant', _('Restaurant & Cafe')
        OTHER = 'other', _('Other Retail')

    name = models.CharField(max_length=120)
    slug = models.SlugField(unique=True, help_text='Used in subdomain / URLs.')
    industry = models.CharField(max_length=20, choices=Industry.choices, default=Industry.SUPERMARKET)
    contact_email = models.EmailField(blank=True)
    phone = models.CharField(max_length=20, blank=True)
    country = models.CharField(max_length=60, default='India')
    timezone = models.CharField(max_length=60, default='Asia/Kolkata')
    created_at = models.DateTimeField(auto_now_add=True)

    # Subscription linkage
    subscription_plan = models.ForeignKey(
        'SubscriptionPlan', on_delete=models.SET_NULL, null=True, related_name='organizations'
    )
    subscription_started_at = models.DateTimeField(null=True, blank=True)
    subscription_status = models.CharField(max_length=20, default='trial')

    # API key used by the on-premise edge device to push events
    api_key = models.CharField(max_length=64, unique=True, blank=True)

    is_active = models.BooleanField(default=True)

    class Meta:
        verbose_name = 'Organization'
        verbose_name_plural = 'Organizations'

    def __str__(self):
        return self.name


class SubscriptionPlan(models.Model):
    """SaaS pricing tier. India-market pricing (proposed starting prices)."""

    name = models.CharField(max_length=40)
    slug = models.SlugField(unique=True)
    price_inr_monthly = models.PositiveIntegerField(help_text='Monthly price in INR')
    camera_min = models.PositiveIntegerField(default=1)
    camera_max = models.PositiveIntegerField(default=2)
    max_stores = models.PositiveIntegerField(default=1)
    features = models.TextField(
        blank=True,
        help_text='Comma-separated list of feature flags included in this plan.',
    )
    is_popular = models.BooleanField(default=False)
    sort_order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['sort_order']

    def __str__(self):
        return f'{self.name} ({self.camera_min}-{self.camera_max} cams)'

    @property
    def feature_list(self):
        return [f.strip() for f in (self.features or '').split(',') if f.strip()]


class User(AbstractUser):
    """User belonging to an Organization (tenant)."""

    class Role(models.TextChoices):
        OWNER = 'owner', _('Owner / Admin')
        MANAGER = 'manager', _('Store Manager')
        ANALYST = 'analyst', _('Analyst')
        VIEWER = 'viewer', _('Viewer')

    organization = models.ForeignKey(
        Organization, on_delete=models.CASCADE, related_name='users', null=True, blank=True
    )
    role = models.CharField(max_length=20, choices=Role.choices, default=Role.OWNER)
    phone = models.CharField(max_length=20, blank=True)
    job_title = models.CharField(max_length=80, blank=True)

    def is_tenant_admin(self):
        return self.role in (self.Role.OWNER, self.Role.MANAGER)


class Store(models.Model):
    """A physical retail store belonging to an Organization."""

    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name='stores')
    name = models.CharField(max_length=120)
    code = models.CharField(max_length=20, blank=True, help_text='Short internal code, e.g. BLR-01')
    address_line = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=80, blank=True)
    state = models.CharField(max_length=80, blank=True)
    country = models.CharField(max_length=60, default='India')
    opening_time = models.TimeField(default='09:00')
    closing_time = models.TimeField(default='21:00')
    area_sqft = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Zones are stored as JSON for simplicity: [{id, name, type}]
    zones = models.JSONField(default=list, blank=True)

    class Meta:
        ordering = ['name']
        unique_together = [('organization', 'code')]

    def __str__(self):
        return f'{self.name} ({self.code})'


class Camera(models.Model):
    """A CCTV / IP camera installed in a store.

    In production the on-premise edge device would connect to the camera via
    RTSP / ONVIF, run YOLO + ByteTrack, and push anonymized events upstream.
    Here we record camera metadata + connection status.
    """

    class Status(models.TextChoices):
        ONLINE = 'online', _('Online')
        OFFLINE = 'offline', _('Offline')
        MAINTENANCE = 'maintenance', _('Maintenance')

    store = models.ForeignKey(Store, on_delete=models.CASCADE, related_name='cameras')
    name = models.CharField(max_length=80)
    location = models.CharField(max_length=120, blank=True, help_text='e.g. Main entrance')
    zone_id = models.CharField(max_length=20, blank=True, help_text='Zone this camera primarily covers')
    rtsp_url = models.CharField(max_length=240, blank=True)
    onvif_device_id = models.CharField(max_length=80, blank=True)
    resolution = models.CharField(max_length=20, default='1080p')
    fps = models.PositiveIntegerField(default=15)
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.ONLINE)
    last_heartbeat = models.DateTimeField(null=True, blank=True)
    installed_at = models.DateTimeField(default=timezone.now)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ['name']

    def __str__(self):
        return f'{self.store.code} / {self.name}'


class POSIntegration(models.Model):
    """Link to a POS / billing system to correlate footfall with transactions."""

    store = models.OneToOneField(Store, on_delete=models.CASCADE, related_name='pos')
    provider = models.CharField(max_length=60, default='generic')
    api_endpoint = models.CharField(max_length=240, blank=True)
    api_key = models.CharField(max_length=120, blank=True)
    is_connected = models.BooleanField(default=False)
    last_sync_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f'{self.store} POS ({self.provider})'
