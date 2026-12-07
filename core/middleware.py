"""Tenant scope middleware + context processor."""

from django.utils.functional import SimpleLazyObject


def _get_tenant(request):
    if not getattr(request, 'user', None) or not request.user.is_authenticated:
        return None
    if not hasattr(request, '_cached_tenant'):
        request._cached_tenant = getattr(request.user, 'organization', None)
    return request._cached_tenant


class TenantScopeMiddleware:
    """Attach `request.tenant` lazily for authenticated users."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.tenant = SimpleLazyObject(lambda: _get_tenant(request))
        return self.get_response(request)


# tenant_context for templates lives in core/context_processors.py
