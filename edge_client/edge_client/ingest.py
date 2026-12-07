"""
Cloud ingest API client.

Pushes anonymized events from the edge device to the RetailVision AI
cloud SaaS API. Uses the organization's API key (issued in the cloud
dashboard) — never any video, image or faceprint data.

Endpoints used:
    POST {API_URL}/api/ingest/events/      bulk event ingest
    POST {API_URL}/api/ingest/heartbeat/   edge device heartbeat
"""

import json
import logging
import time
import urllib.request
import urllib.error
from dataclasses import dataclass, asdict
from typing import List, Dict, Optional

log = logging.getLogger("edge.ingest")


@dataclass
class Event:
    store_id: int
    camera_id: Optional[int]
    event_type: str          # footfall_entry / footfall_exit / zone_enter / zone_leave / queue_snapshot / occupancy
    timestamp: str           # ISO 8601
    visitor_token: str = ""
    zone_id: str = ""
    value: float = 0.0
    meta: Dict = None


class CloudClient:
    """Tiny requests-free HTTP client (urllib only — no extra deps)."""

    def __init__(self, api_url: str, api_key: str, timeout: int = 10,
                 max_retries: int = 3):
        self.api_url = api_url.rstrip('/')
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self._batch: List[Dict] = []

    def queue(self, event: Event):
        self._batch.append(asdict(event))

    def flush(self) -> int:
        """Flush queued events. Returns count of events successfully sent."""
        if not self._batch:
            return 0
        payload = {"events": self._batch}
        sent = self._post("/api/ingest/events/", payload)
        if sent:
            self._batch = []
        return len(self._batch) if not sent else 0  # remaining

    def heartbeat(self, store_id: int, camera_id: Optional[int],
                  fps: float, status: str = "online"):
        self._post("/api/ingest/heartbeat/", {
            "store_id": store_id,
            "camera_id": camera_id,
            "fps": fps,
            "status": status,
            "ts": time.time(),
        })

    def post_journey(self, store_id: int, journey: Dict):
        """Push a completed customer journey record."""
        payload = {
            "store_id": store_id,
            "visitor_token": journey.get("visitor_token", ""),
            "entry_at": journey.get("entry_at"),
            "exit_at": journey.get("exit_at"),
            "path": journey.get("path", []),
        }
        return self._post("/api/ingest/journey/", payload)

    def _post(self, path: str, payload: dict) -> bool:
        url = f"{self.api_url}{path}"
        data = json.dumps(payload).encode("utf-8")
        headers = {
            "Content-Type": "application/json",
            "X-API-Key": self.api_key,
        }
        for attempt in range(self.max_retries):
            try:
                req = urllib.request.Request(url, data=data, headers=headers,
                                             method="POST")
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    if 200 <= resp.status < 300:
                        return True
                    log.warning("HTTP %s from %s", resp.status, url)
            except urllib.error.HTTPError as e:
                log.warning("HTTPError %s from %s: %s", e.code, url, e.reason)
                if e.code in (401, 403):
                    return False  # auth problem — don't retry
            except Exception as e:
                log.warning("Error posting to %s: %s", url, e)
            time.sleep(0.5 * (attempt + 1))
        return False
