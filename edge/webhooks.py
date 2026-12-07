"""
Webhook delivery — fires HTTP POST callbacks when alerts fire.

The webhook delivery runs synchronously inside the alert firing path
(in production this would be a Celery task). We sign the payload with
HMAC-SHA256 using the webhook's secret, sent in the X-RV-Signature
header.
"""

import hashlib
import hmac
import json
import logging
import urllib.request
from typing import Dict

from alerts.models import AlertEvent
from edge.models import Webhook

log = logging.getLogger("webhook")


def deliver_alert(event: AlertEvent, payload: Dict = None) -> int:
    """Deliver `event` to all matching webhooks for the event's store.

    Returns the number of webhooks the event was delivered to.
    """
    payload = payload or {
        'event_id': event.id,
        'title': event.title,
        'message': event.message,
        'severity': event.severity,
        'status': event.status,
        'store_code': event.store.code,
        'store_name': event.store.name,
        'triggered_at': event.triggered_at.isoformat(),
        'rule_code': event.rule.code if event.rule else None,
    }
    body = json.dumps(payload).encode('utf-8')
    delivered = 0
    for hook in Webhook.objects.filter(store=event.store, enabled=True):
        if not hook.matches(event.rule.code if event.rule else ''):
            continue
        try:
            sig = hmac.new(hook.secret.encode('utf-8'), body, hashlib.sha256).hexdigest()
            req = urllib.request.Request(
                hook.url, data=body,
                headers={
                    'Content-Type': 'application/json',
                    'X-RV-Signature': f'sha256={sig}',
                    'X-RV-Event': event.rule.code if event.rule else 'alert',
                },
                method='POST',
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                if 200 <= resp.status < 300:
                    delivered += 1
                    from .models import Notification
                    Notification.objects.create(
                        event=event, channel='whatsapp',  # closest semantic match
                        recipient=hook.url, payload=payload, delivered=True,
                    )
                else:
                    log.warning("Webhook %s returned HTTP %s", hook.url, resp.status)
        except Exception as e:
            log.warning("Webhook %s failed: %s", hook.url, e)
    return delivered
