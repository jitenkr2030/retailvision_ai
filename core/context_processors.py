"""Context processors and helpers shared across templates."""

from django.conf import settings
from django.db.models import Count, Q


def tenant_context(request):
    tenant = getattr(request, 'tenant', None)
    store_id = request.session.get('current_store_id')

    cameras_online = 0
    cameras_total = 0
    if store_id and getattr(request, 'user', None) and request.user.is_authenticated:
        try:
            from core.models import Store, Camera
            store = Store.objects.filter(id=store_id, organization=request.user.organization).first()
            if store:
                cameras_total = Camera.objects.filter(store=store).count()
                cameras_online = Camera.objects.filter(store=store, status='online').count()
        except Exception:
            pass

    return {
        'current_tenant': tenant,
        'current_store_id': store_id,
        'currency_symbol': settings.RV_CURRENCY_SYMBOL,
        'cameras_online': cameras_online,
        'cameras_total': cameras_total,
    }
