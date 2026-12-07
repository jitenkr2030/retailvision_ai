"""
Edge device main runner.

    python -m edge_client --rtsp rtsp://... --store-id 1 --camera-id 2
    python -m edge_client --synthetic --store-id 1 --camera-id 1
    python -m edge_client --video /path/to/sample.mp4 --store-id 1

The runner:
    1. Opens a video source (RTSP / file / synthetic)
    2. For each frame: detect -> track -> resolve zones -> emit events
    3. Counts tripwire crossings as footfall entry/exit
    4. Periodically snapshots zone occupancy, queue length, dwell
    5. Pushes events to the cloud in batches
    6. Sends heartbeat every N seconds
    7. Optionally streams annotated MJPEG to localhost for the live view
"""

import argparse
import hashlib
import logging
import os
import random
import signal
import sys
import time
from datetime import datetime, timezone
from typing import List

import cv2

from .detector import MotionDetector, draw_detections
from .tracker import CentroidTracker
from .zones import Zone, ZoneResolver, Tripwire, crossed_tripwire
from .synthetic import SyntheticStoreCamera
from .ingest import CloudClient, Event

log = logging.getLogger("edge")


def _iso_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _visitor_token(track_id: int, salt: str = "") -> str:
    """Opaque hash. Never an identifying faceprint — just a stable per-track token."""
    h = hashlib.sha1(f"{track_id}|{salt}".encode()).hexdigest()[:16]
    return f"vt_{h}"


def make_default_zones(width: int, height: int) -> List[Zone]:
    """Default zone layout for an overhead entrance camera."""
    return [
        Zone(id="ent", name="Entrance", type="entry",
             polygon=[(width // 2 - 80, 0), (width // 2 + 80, 0),
                      (width // 2 + 80, height // 3),
                      (width // 2 - 80, height // 3)]),
        Zone(id="grc", name="Grocery", type="shelf",
             polygon=[(0, 0), (60, 0), (60, height), (0, height)]),
        Zone(id="prod", name="Produce", type="shelf",
             polygon=[(width - 60, 0), (width, 0),
                      (width, height), (width - 60, height)]),
        Zone(id="que", name="Checkout Queue", type="queue",
             polygon=[(0, height - 80), (width, height - 80),
                      (width, height), (0, height)]),
    ]


def make_default_tripwire(width: int, height: int) -> Tripwire:
    return Tripwire(id="door",
                    a=(width // 2 - 80, height // 2),
                    b=(width // 2 + 80, height // 2),
                    direction="north_to_south")


class EdgeRunner:
    def __init__(self, source, store_id, camera_id, cloud: CloudClient,
                 width=640, height=480, frame_interval=2,
                 snapshot_interval=15.0, stream_port=None):
        self.source = source
        self.store_id = store_id
        self.camera_id = camera_id
        self.cloud = cloud
        self.width = width
        self.height = height
        self.frame_interval = frame_interval
        self.snapshot_interval = snapshot_interval
        self.stream_port = stream_port

        self.detector = MotionDetector(resize_to=(width, height))
        self.tracker = CentroidTracker(max_distance=80, max_disappeared=30)
        self.zones = make_default_zones(width, height)
        self.tripwire = make_default_tripwire(width, height)
        self.zone_resolver = ZoneResolver(self.zones)

        # Per-track state for dwell + zone transitions
        self.track_zone = {}        # tid -> current zone_id
        self.track_enter_time = {}  # tid -> first-seen timestamp
        self.track_path = {}        # tid -> list of {ts, zone_id, action}
        self.exited_tracks = []     # list of (tid, journey_dict) ready to push
        self.last_snapshot = time.time()
        self.last_heartbeat = 0.0
        self.entry_count = 0
        self.exit_count = 0
        self.frame_idx = 0
        self.running = True

    def stop(self, *a):
        self.running = False

    def run(self):
        signal.signal(signal.SIGINT, self.stop)
        signal.signal(signal.SIGTERM, self.stop)
        log.info("Edge runner started: store=%s camera=%s", self.store_id, self.camera_id)

        # Optional MJPEG stream server for the live view
        stream_server = None
        if self.stream_port:
            from .stream import MJpegServer
            stream_server = MJpegServer(self.stream_port)
            stream_server.start()

        while self.running:
            ok, frame = self.source.read()
            if not ok or frame is None:
                log.warning("Source returned no frame; sleeping")
                time.sleep(0.2)
                continue

            if self.frame_idx % self.frame_interval == 0:
                self._process_frame(frame, stream_server)
            self.frame_idx += 1

            # Heartbeat every 30 s
            now = time.time()
            if now - self.last_heartbeat > 30:
                fps = self._estimate_fps()
                try:
                    self.cloud.heartbeat(self.store_id, self.camera_id, fps)
                except Exception as e:
                    log.warning("heartbeat failed: %s", e)
                self.last_heartbeat = now

            # Periodic snapshot
            if now - self.last_snapshot > self.snapshot_interval:
                self._snapshot()
                self.last_snapshot = now

            # Flush events every ~2 s
            if self.frame_idx % 30 == 0:
                self.cloud.flush()

        # Cleanup
        self.cloud.flush()
        if stream_server:
            stream_server.stop()
        try:
            self.source.release()
        except Exception:
            pass
        log.info("Edge runner stopped. entries=%s exits=%s", self.entry_count, self.exit_count)

    def _process_frame(self, frame, stream_server=None):
        detections = self.detector.detect(frame)
        tracks = self.tracker.update(
            [(d.cx, d.cy) for d in detections],
            self.frame_idx,
            zone_resolver=self.zone_resolver,
        )

        # Detect tripwire crossings + zone transitions per track
        now_iso = _iso_now()
        for tid, t in tracks.items():
            if len(t.history) < 2:
                continue
            prev = t.history[-2]
            curr = t.history[-1]
            cross = crossed_tripwire(prev, curr, self.tripwire)
            if cross and cross.endswith(":in") and tid not in self.track_enter_time:
                self.track_enter_time[tid] = time.time()
                self.track_path[tid] = [{'ts': now_iso, 'zone_id': 'ent', 'action': 'enter'}]
                self.entry_count += 1
                self.cloud.queue(Event(
                    store_id=self.store_id, camera_id=self.camera_id,
                    event_type="footfall_entry",
                    timestamp=now_iso,
                    visitor_token=_visitor_token(tid),
                    zone_id="ent",
                ))
            elif cross and cross.endswith(":out"):
                enter_t = self.track_enter_time.pop(tid, None)
                if enter_t:
                    dwell = time.time() - enter_t
                    self.exit_count += 1
                    self.cloud.queue(Event(
                        store_id=self.store_id, camera_id=self.camera_id,
                        event_type="footfall_exit",
                        timestamp=now_iso,
                        visitor_token=_visitor_token(tid),
                        zone_id="exit",
                        value=dwell,
                    ))
                    # Finalize journey record
                    path = self.track_path.pop(tid, [])
                    if path:
                        self.exited_tracks.append({
                            'visitor_token': _visitor_token(tid),
                            'entry_at': path[0]['ts'],
                            'exit_at': now_iso,
                            'path': path,
                        })

            # Zone transitions
            current_zone = t.zone_id
            previous_zone = self.track_zone.get(tid)
            if current_zone != previous_zone:
                if previous_zone is not None:
                    self.cloud.queue(Event(
                        store_id=self.store_id, camera_id=self.camera_id,
                        event_type="zone_leave",
                        timestamp=now_iso,
                        visitor_token=_visitor_token(tid),
                        zone_id=previous_zone,
                    ))
                    if tid in self.track_path:
                        self.track_path[tid].append({'ts': now_iso, 'zone_id': previous_zone, 'action': 'leave'})
                if current_zone is not None:
                    self.cloud.queue(Event(
                        store_id=self.store_id, camera_id=self.camera_id,
                        event_type="zone_enter",
                        timestamp=now_iso,
                        visitor_token=_visitor_token(tid),
                        zone_id=current_zone,
                    ))
                    if tid in self.track_path:
                        self.track_path[tid].append({'ts': now_iso, 'zone_id': current_zone, 'action': 'enter'})
                self.track_zone[tid] = current_zone

        # Push any finalized journey records via /api/ingest/journey/
        while self.exited_tracks:
            j = self.exited_tracks.pop(0)
            try:
                self.cloud.post_journey(self.store_id, j)
            except Exception as e:
                log.debug("journey post failed: %s", e)

        # Annotated frame for live stream
        if stream_server is not None:
            annotated = draw_detections(frame, detections, tracks)
            stream_server.set_frame(annotated)

    def _snapshot(self):
        """Periodic snapshot: occupancy, queue length, zone population."""
        now = _iso_now()
        zone_count = {z.id: 0 for z in self.zones}
        for tid, t in self.tracker.tracks.items():
            if t.zone_id in zone_count:
                zone_count[t.zone_id] += 1
        total_occ = sum(zone_count.values())

        self.cloud.queue(Event(
            store_id=self.store_id, camera_id=self.camera_id,
            event_type="occupancy",
            timestamp=now,
            value=float(total_occ),
            meta={"per_zone": zone_count},
        ))
        # Queue zone specific snapshot
        queue_count = zone_count.get("que", 0)
        self.cloud.queue(Event(
            store_id=self.store_id, camera_id=self.camera_id,
            event_type="queue_snapshot",
            timestamp=now,
            value=float(queue_count),
            zone_id="que",
            meta={"queue_length": queue_count, "wait_estimate": queue_count * 12.0},
        ))

    def _estimate_fps(self) -> float:
        return 1.0 / max(0.001, getattr(self, "_frame_dt", 1.0 / 15))


def build_source(args):
    if args.synthetic:
        return SyntheticStoreCamera(width=args.width, height=args.height,
                                    fps=args.fps, seed=args.seed,
                                    arrival_rate=args.arrival_rate)
    elif args.video:
        cap = cv2.VideoCapture(args.video)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open video file: {args.video}")
        return cap
    elif args.rtsp:
        cap = cv2.VideoCapture(args.rtsp, cv2.CAP_FFMPEG)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        if not cap.isOpened():
            raise RuntimeError(f"Cannot open RTSP stream: {args.rtsp}")
        return cap
    else:
        raise ValueError("Must specify --rtsp, --video or --synthetic")


def main(argv=None):
    p = argparse.ArgumentParser(description="RetailVision AI Edge Device")
    src = p.add_argument_group("source")
    src.add_argument("--rtsp", help="RTSP URL of the CCTV camera")
    src.add_argument("--video", help="Path to a video file (testing)")
    src.add_argument("--synthetic", action="store_true",
                     help="Use a synthetic video source (demo / sandbox)")
    src.add_argument("--width", type=int, default=640)
    src.add_argument("--height", type=int, default=480)
    src.add_argument("--fps", type=int, default=15)
    src.add_argument("--seed", type=int, default=42)
    src.add_argument("--arrival-rate", type=float, default=0.18,
                     help="Synthetic source: probability of a new walker per frame")

    conn = p.add_argument_group("cloud")
    conn.add_argument("--api-url", default=os.environ.get("RV_API_URL", "http://localhost:3000"))
    conn.add_argument("--api-key", default=os.environ.get("RV_API_KEY", "rv_demo_api_key_metromart_0001"))
    conn.add_argument("--store-id", type=int, required=True)
    conn.add_argument("--camera-id", type=int, default=None)

    out = p.add_argument_group("output")
    out.add_argument("--stream-port", type=int, default=None,
                     help="If set, serve annotated MJPEG on this port for the live view")
    out.add_argument("--frame-interval", type=int, default=2,
                     help="Process every Nth frame (1 = every frame)")
    out.add_argument("--snapshot-interval", type=float, default=15.0)
    out.add_argument("--log-level", default="INFO")
    args = p.parse_args(argv)

    logging.basicConfig(level=args.log_level,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")

    source = build_source(args)
    cloud = CloudClient(api_url=args.api_url, api_key=args.api_key)
    runner = EdgeRunner(
        source=source, store_id=args.store_id, camera_id=args.camera_id,
        cloud=cloud, width=args.width, height=args.height,
        frame_interval=args.frame_interval,
        snapshot_interval=args.snapshot_interval,
        stream_port=args.stream_port,
    )
    runner.run()


if __name__ == "__main__":
    main()
