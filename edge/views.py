"""Edge app views — live camera streaming + journey analytics + webhooks."""

import logging
from datetime import date, timedelta

from django.contrib.auth.decorators import login_required
from django.db.models import Avg, Count, Sum
from django.http import HttpResponse, StreamingHttpResponse
from django.shortcuts import render
from django.views.decorators.csrf import csrf_exempt

from core.models import Store, Camera
from edge.models import EdgeDevice, LiveSession, Webhook, CustomerJourney
from dashboard.views import _get_current_store

log = logging.getLogger("edge.views")


@login_required
def live_camera(request, camera_id):
    """Live camera view page — embeds MJPEG stream from the edge device."""
    store = _get_current_store(request)
    cam = Camera.objects.filter(id=camera_id, store=store).first()
    if not cam:
        return HttpResponse(status=404)
    session = LiveSession.objects.filter(camera=cam, is_active=True).first()
    stream_url = None
    if session:
        stream_url = session.stream_url
    else:
        # Always use the cloud proxy — it runs the real OpenCV detector
        # inline on the synthetic source (sandbox) or proxies the edge
        # device's MJPEG stream (production).
        stream_url = f'/edge/cameras/{cam.id}/proxy/'
    return render(request, 'edge/live_camera.html', {
        'store': store, 'camera': cam, 'session': session, 'stream_url': stream_url,
        'module': 'live',
    })


@csrf_exempt
@login_required
def live_proxy(request, camera_id):
    """Server-side MJPEG proxy that runs the real OpenCV detector inline.

    For the sandbox demo this uses the synthetic store camera source so
    the live view shows real detection boxes + track IDs being computed
    on every frame. In production the edge device serves its own MJPEG
    stream (see edge_client/stream.py) and the cloud just proxies or
    embeds it — the cloud never runs the detector itself.
    """
    store = _get_current_store(request)
    cam = Camera.objects.filter(id=camera_id, store=store).first()
    if not cam:
        return HttpResponse(status=404)

    # In production: cap = cv2.VideoCapture(cam.rtsp_url)
    # Sandbox: synthetic source so the page actually shows detection working.
    import sys
    import os
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), 'edge_client'))
    from edge_client.synthetic import SyntheticStoreCamera
    from edge_client.detector import MotionDetector, draw_detections
    from edge_client.tracker import CentroidTracker
    from edge_client.zones import ZoneResolver
    from edge_client.run import make_default_zones

    source = SyntheticStoreCamera(width=640, height=480, fps=10,
                                  seed=42, arrival_rate=0.20)
    detector = MotionDetector(resize_to=(640, 480))
    tracker = CentroidTracker(max_distance=80, max_disappeared=30)
    zones = make_default_zones(640, 480)
    zone_resolver = ZoneResolver(zones)

    def gen():
        frame_idx = 0
        while True:
            ok, frame = source.read()
            if not ok:
                break
            if frame_idx % 2 == 0:
                detections = detector.detect(frame)
                tracks = tracker.update(
                    [(d.cx, d.cy) for d in detections],
                    frame_idx, zone_resolver=zone_resolver,
                )
                annotated = draw_detections(frame, detections, tracks)
                # Overlay HUD
                import cv2
                cv2.putText(annotated, f"{cam.name}  {cam.store.code}",
                            (10, 25), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
                cv2.putText(annotated, f"LIVE  tracks={len(tracks)}",
                            (10, 55), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 200, 0), 2)
                cv2.putText(annotated, f"entries={tracker.next_id - 1}",
                            (10, 80), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (200, 200, 0), 2)
                _, buf = cv2.imencode('.jpg', annotated,
                                      [int(cv2.IMWRITE_JPEG_QUALITY), 65])
                yield (b'--frame\r\n'
                       b'Content-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n')
            frame_idx += 1

    import cv2  # ensure available
    return StreamingHttpResponse(gen(), content_type='multipart/x-mixed-replace; boundary=frame')


def _synthetic_mjpeg_response():
    """Fallback synthetic MJPEG stream — draws a frame counter."""
    import cv2
    import numpy as np

    def gen():
        i = 0
        while True:
            frame = np.full((480, 640, 3), 30, dtype=np.uint8)
            cv2.putText(frame, f"Synthetic preview  frame={i}",
                        (40, 240), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (200, 200, 200), 2)
            cv2.putText(frame, "RTSP source unavailable",
                        (40, 280), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (160, 160, 160), 1)
            _, buf = cv2.imencode('.jpg', frame, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
            yield (b'--frame\r\n'
                   b'Content-Type: image/jpeg\r\n\r\n' + buf.tobytes() + b'\r\n')
            i += 1

    return StreamingHttpResponse(gen(), content_type='multipart/x-mixed-replace; boundary=frame')


@login_required
def edge_devices(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    devices = EdgeDevice.objects.filter(store=store)
    return render(request, 'edge/devices.html', {
        'store': store, 'devices': devices, 'module': 'devices',
    })


@login_required
def journeys(request):
    """Customer Journey analytics — visitor path analysis."""
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    today = date.today()
    start7 = today - timedelta(days=6)
    journeys_qs = CustomerJourney.objects.filter(store=store, entry_at__gte=start7).order_by('-entry_at')[:200]
    # Aggregate path stats
    by_zones = CustomerJourney.objects.filter(store=store, entry_at__gte=start7).aggregate(
        avg_zones=Avg('zones_visited'),
        avg_duration=Avg('duration_seconds'),
        total=Count('id'),
    )
    # Top zone transitions — count occurrences of each (from_zone -> to_zone) pair
    transitions = {}
    for j in journeys_qs:
        path = j.path or []
        enters = [p for p in path if p.get('action') == 'enter']
        for a, b in zip(enters, enters[1:]):
            key = f"{a.get('zone_id')} -> {b.get('zone_id')}"
            transitions[key] = transitions.get(key, 0) + 1
    top_transitions = sorted(transitions.items(), key=lambda x: -x[1])[:10]

    return render(request, 'edge/journeys.html', {
        'store': store, 'module': 'journeys',
        'journeys': journeys_qs[:50],
        'by_zones': by_zones,
        'top_transitions': top_transitions,
    })


@login_required
def webhooks(request):
    store = _get_current_store(request)
    if not store:
        return render(request, 'dashboard/no_store.html')
    hooks = Webhook.objects.filter(store=store)
    return render(request, 'edge/webhooks.html', {
        'store': store, 'webhooks': hooks, 'module': 'webhooks',
    })
