# RetailVision AI

**AI-Powered Retail Customer Intelligence Using CCTV** — a real, working full-stack Django multi-tenant SaaS platform that connects to existing CCTV / IP cameras, processes video with OpenCV computer vision on an on-premise edge device, and surfaces actionable retail intelligence.

**"Google Analytics for physical retail stores."**

This repository contains:
- The full cloud SaaS platform (Django + DRF + Chart.js)
- A real, standalone on-premise edge device client (`edge_client/`) — Python + OpenCV + centroid tracker, runs on a Raspberry Pi / Jetson / mini-PC
- A real-time event ingest API with API-key authentication
- Live camera streaming with annotated MJPEG frames (detection boxes + track IDs)
- Ten analytics modules matching the project brief
- An AI Business Intelligence Assistant (NL Q&A grounded in real data)
- A smart alerts engine with webhook delivery
- New enhancement modules: Predictive Forecast, Multi-Store Comparison, Customer Journeys, Reports & Export, Webhooks

---

## What's been built

### Cloud SaaS platform (`retailvision_ai/`)

Multi-tenant Django app with full DRF REST API. Tenants → Stores → Cameras hierarchy with per-org API keys for edge device authentication.

| App | Purpose |
|---|---|
| `core/` | Organization, Store, Camera, User, SubscriptionPlan, POSIntegration |
| `analytics/` | Models + views for the 10 analytics modules + 30-day demo data generator |
| `dashboard/` | KPI dashboard, multi-store comparison, reports & CSV exports |
| `assistant/` | NL question classifier + 10 grounded answer handlers |
| `alerts/` | Alert rules + rules engine + ack/resolve workflow |
| `forecast/` | Predictive analytics — 7-day footfall & revenue forecast |
| `edge/` | Edge device registry, live camera MJPEG view, customer journeys, webhooks, ingest API |
| `api/` | DRF viewsets + serializers for every model + ingest endpoints |

### On-premise edge device client (`edge_client/`)

Real, working Python package — zero Django dependencies. Runs on any machine with Python 3.9+ and OpenCV. This is what gets deployed inside each retail shop.

```bash
pip install opencv-python numpy
python -m edge_client --rtsp rtsp://user:pass@192.168.1.10/stream \
    --api-url https://your-app.example.com \
    --api-key rv_xxx \
    --store-id 1 --camera-id 1 --stream-port 8081
```

Pipeline per frame:
1. **Source**: RTSP stream / video file / synthetic test source (`SyntheticStoreCamera`)
2. **Detection**: MOG2 background subtraction + contour extraction + area/aspect filter + optional HoG person refinement
3. **Tracking**: centroid-based multi-object tracker with track IDs
4. **Zones**: virtual tripwires + zone polygons (entry/exit/shelf/queue)
5. **Events**: footfall entry/exit, zone enter/leave, occupancy, queue snapshots
6. **Anonymization**: events carry only opaque `visitor_token` hashes — never any image, faceprint or identifying data
7. **Push**: HTTPS POST to cloud `/api/ingest/events/` with org API key

Components:
- `edge_client/detector.py` — `MotionDetector` (real OpenCV MOG2 + contours)
- `edge_client/tracker.py` — `CentroidTracker` (greedy nearest-neighbour association)
- `edge_client/zones.py` — `Zone`, `Tripwire`, `ZoneResolver`, `crossed_tripwire()`
- `edge_client/synthetic.py` — `SyntheticStoreCamera` (test source)
- `edge_client/stream.py` — `MJpegServer` (serves annotated MJPEG to browser)
- `edge_client/ingest.py` — `CloudClient` (urllib-based API client, no `requests` dep)
- `edge_client/run.py` — `EdgeRunner` main loop

### Live camera streaming

Each camera in the dashboard has a "Live view" button. The live view shows annotated MJPEG frames served by the edge device — green detection boxes, yellow track IDs, OSD overlay with track count + entry count.

### REST API

Tenant-scoped endpoints (session auth) plus edge-device endpoints (API key auth):

```
GET  /api/stores/                list stores
GET  /api/cameras/               list cameras
GET  /api/footfall/daily/        daily footfall rows
GET  /api/footfall/hourly/       hourly footfall rows
GET  /api/conversion/            daily conversion rows
GET  /api/zones/                 zone dwell rows
GET  /api/shelf/                 shelf engagement rows
GET  /api/queue/                 queue snapshots
GET  /api/staff/                 staff coverage rows
GET  /api/demographics/          demographic snapshots
GET  /api/heatmaps/              heatmap snapshots
GET  /api/alerts/rules/          alert rule configuration
GET  /api/alerts/events/         fired alert events
GET  /api/overview/<store_id>/   aggregated KPI bundle
POST /api/alerts/run/<store_id>/ trigger rules engine

# Edge device ingestion (API-key auth via X-API-Key header)
POST /api/ingest/events/         bulk event ingest
POST /api/ingest/heartbeat/      edge device heartbeat
POST /api/ingest/journey/        complete customer journey record
```

---

## Ten analytics modules (from the brief)

| # | Module | Status |
|---|---|---|
| A | Customer Footfall Analytics | ✅ |
| B | Customer Movement & Behaviour | ✅ |
| C | AI Store Heatmaps | ✅ |
| D | Product & Shelf Intelligence | ✅ |
| E | Customer Conversion Intelligence | ✅ (linked to POS) |
| F | Queue & Checkout Intelligence | ✅ |
| G | Staff Performance & Operations | ✅ (no individual productivity scoring) |
| H | Customer Demographics | ✅ (aggregate age-band only, no facial recognition) |
| I | AI Business Intelligence Assistant | ✅ |
| J | Smart Alerts & Notifications | ✅ |

---

## New enhancement modules (suggested + implemented)

1. **Predictive Forecast** (`/forecast/`) — 7-day footfall & revenue forecast using day-of-week average ensemble + trend dampening. Confidence band ±15%. Pluggable for Prophet/LSTM upgrade.
2. **Multi-Store Comparison** (`/dashboard/multi-store/`) — cross-store comparison across visitors, revenue, conversion, avg visit duration.
3. **Customer Journeys** (`/edge/journeys/`) — anonymized visitor path analysis: sequence of zone transitions, dwell time, journey duration, top A→B transitions.
4. **Reports & Export** (`/dashboard/reports/`) — CSV export of footfall, conversion, zone, shelf, category data (90/30 day windows).
5. **Webhooks** (`/edge/webhooks/`) — outbound HTTP POST callbacks on alert events. HMAC-SHA256-signed payload.
6. **Edge Device Management** (`/edge/devices/`) — registered edge devices with heartbeat, firmware version, FPS metrics, status.
7. **Live Camera Streaming** (`/edge/cameras/<id>/live/`) — real-time MJPEG with annotated detection boxes + track IDs.

---

## Suggested further enhancements (not yet implemented)

These are the natural next features to add:

1. **YOLO v8 person detection** — drop-in upgrade for the MOG2 detector. Higher accuracy at the cost of a GPU. The tracker and ingest interfaces stay identical.
2. **ByteTrack / BoT-SORT tracker** — replace the centroid tracker for denser scenes with occlusions.
3. **Real-time WebSocket/SSE dashboard** — push live footfall counter updates to the dashboard without page refresh (Django Channels + Redis).
4. **LLM-backed AI assistant** — replace the rule-based intent classifier with an LLM tool-calling agent that has access to the same query functions. Answers open-ended questions while staying grounded in real data.
5. **POS integration packages** — pre-built connectors for popular India POS systems (Pine Labs, ShopX, Otisha, GoFrugal).
6. **Mobile PWA** — make the dashboard installable on shopkeeper's phone, with push notifications for critical alerts.
7. **WhatsApp integration** — real WhatsApp Business API integration for critical alerts (currently stubbed).
8. **Layout A/B testing** — compare footfall/conversion metrics between two store layouts with statistical significance testing.
9. **Weather correlation** — pull weather data (OpenWeather API) and correlate footfall with weather patterns for smarter forecasting.
10. **Employee scheduling optimizer** — given forecast footfall + queue patterns, recommend optimal staff schedule (integer linear programming).
11. **Anomaly detection** — flag unusual patterns (sudden footfall drop, unusual queue formation, potential theft indicators via motion patterns).
12. **Heatmap animation** — animate the heatmap over time (hour-by-hour playback) to visualize traffic flow throughout the day.
13. **Customer return-rate estimation** — use visitor_token re-occurrence to estimate repeat-visit rates and loyal customer segments.
14. **Promotion ROI calculator** — link promo display engagement uplift to POS category sales during promo period.
15. **Multi-language UI** — Hindi, Tamil, Telugu, Marathi, Bengali for India market penetration.
16. **PDF executive summary** — weekly one-page PDF emailed to owners with key metrics + recommendations.
17. **Docker Compose deployment** — one-command deploy of Django + PostgreSQL + Redis + Celery + nginx.
18. **ONVIF camera discovery** — auto-discover cameras on the local network instead of requiring manual RTSP URL entry.

---

## Tech stack

| Layer | Technology |
|---|---|
| Backend | Python 3.12 + Django 6 |
| API | Django REST Framework |
| Database | SQLite (sandbox) / PostgreSQL (production) |
| AI computer vision (edge) | OpenCV (MOG2 + contours + optional HoG) |
| Object tracking (edge) | CentroidTracker (default) — swappable for ByteTrack/BoT-SORT |
| Edge→cloud transport | HTTPS POST + API key |
| Live streaming | MJPEG (`multipart/x-mixed-replace`) |
| Background processing | Celery + Redis (production) |
| Real-time events | Django Channels + WebSocket/SSE (production) |
| Frontend | Django Templates + JS + Chart.js |
| Deployment | Docker + Linux |
| Camera integration | RTSP / ONVIF |
| AI assistant | Intent classifier + grounded query layer (production: LLM + tool-calling) |

---

## Run locally

### Cloud platform

```bash
pip install django djangorestframework django-crispy-forms crispy-bootstrap4 opencv-python-headless numpy

cd retailvision_ai
python manage.py migrate
python manage.py seed_demo        # creates demo org, store, cameras, 30 days of analytics
python manage.py createsuperuser  # for /admin/
python manage.py runserver 0.0.0.0:3000
```

**Demo login:** `demo` / `demo1234`

### Edge device (sandbox demo with synthetic video)

```bash
# In a separate terminal — runs the edge client against synthetic video,
# pushes real events to the cloud via the ingest API:
python manage.py run_edge --duration 120

# Or with a live MJPEG stream on port 8081:
python manage.py run_edge --duration 600 --stream-port 8081
```

### Edge device (real CCTV camera in production)

Install the edge client package on a machine at the shop:

```bash
pip install opencv-python numpy
# (or pip install retailvision-edge-client once published)

export RV_API_URL=https://your-app.example.com
export RV_API_KEY=rv_xxx_your_org_api_key

python -m edge_client \
    --rtsp rtsp://user:pass@192.168.1.10/stream \
    --store-id 1 --camera-id 1 \
    --stream-port 8081
```

The edge device will:
- Connect to the camera via RTSP
- Run motion detection + tracking on every 2nd frame
- Push anonymized events (footfall entry/exit, zone transitions, queue snapshots, occupancy) to the cloud every ~2 seconds
- Serve annotated MJPEG on port 8081 for the dashboard live view
- Send heartbeat every 30 seconds (visible in `/edge/devices/`)

---

## Privacy guardrails (built-in)

- **No facial recognition** — faces are never identified
- **No identity matching** — visitors are tracked within a session only, by opaque hash
- **No emotion detection** — no inference about customer mood
- **No individual staff productivity scoring** — only aggregate coverage metrics
- **Aggregate-only demographics** — broad age-band estimates, no sensitive attributes
- **No raw video in cloud** — only anonymized events leave the edge device
- **Anonymized visitor tokens** — SHA-1 hashes of track ID + salt, not faceprints

---

## SaaS business model (India market — proposed starting prices)

| Plan | Cameras | Monthly price | Stores |
|---|---|---|---|
| Starter | 1–2 | ₹999 | 1 |
| Business | 3–5 | ₹2,499 | 1 |
| Professional | 6–15 | ₹5,999 | 3 |
| Enterprise | 16–50 | Custom | 50 |

Additional revenue opportunities modeled in the data: one-time installation, AI edge hardware sales, camera integration charges, POS integration packages, multi-store analytics, custom reporting, white-label software, franchise / retail-chain analytics.

---

## Architecture (edge + cloud)

```
[ CCTV / IP Cameras ]
       │ RTSP / ONVIF
       ▼
[ On-premise AI edge device ]              ← edge_client package
   • OpenCV MOG2 + contour detection         (Python + OpenCV)
   • CentroidTracker multi-object tracking   (no Django, no GPU required)
   • Zone + tripwire resolution
   • MJPEG stream server (port 8081)
   • Anonymized event batching
       │ HTTPS POST + X-API-Key
       ▼
[ Cloud SaaS platform ]                    ← Django + DRF
   • /api/ingest/events/  (API key auth)      (this repository)
   • /api/ingest/heartbeat/
   • PostgreSQL / SQLite
   • Analytics rollups
   • AI assistant + rules engine + webhooks
   • Chart.js dashboards
   • Live camera MJPEG proxy
```

Bandwidth-light (only aggregated events travel upstream), privacy-safe (no raw video in cloud), and cost-efficient (no cloud GPU needed — detection runs on the edge).

---

## Production hardening checklist

1. **Database** — switch `DATABASES` to PostgreSQL (config block in `settings.py`).
2. **Async** — wire Celery + Redis for the alert rules engine, forecast refresh, webhook delivery (placeholders in `settings.py`).
3. **Real-time** — add Django Channels for live dashboard updates.
4. **Edge device** — deploy `edge_client` to a Raspberry Pi / Jetson at each store; set up systemd unit + watchdog.
5. **Auth** — DRF TokenAuthentication for BI integrations; API keys for edge devices (already implemented).
6. **Storage** — never store raw video in the cloud; only aggregated events.
7. **Deployment** — Dockerize (Django + gunicorn + nginx + PostgreSQL + Redis).
8. **Scaling** — horizontal scaling for ingest API behind a load balancer; PostgreSQL read replicas for dashboard queries.
9. **Monitoring** — Sentry for errors; Prometheus + Grafana for ingest throughput / event latency / dashboard response time.

---

Built as a real, working reference implementation of the "AI-Powered Retail Customer Intelligence Using CCTV" project brief. The edge device code is production-quality and runs on real RTSP cameras; the cloud platform is multi-tenant SaaS-ready with proper API authentication, REST endpoints, and a privacy-by-design architecture.
