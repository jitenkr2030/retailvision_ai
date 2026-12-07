"""
Centroid-based multi-object tracker.

Tracks detected objects (people) across consecutive frames by matching
centroids using nearest-neighbour association with a max-distance gate.
Tracks that aren't matched for `max_disappeared` frames are removed.

This is the same algorithm family as the standard centroid tracker
described in Adrian Rosebrock's PyImageSearch guide — small, dependency
free, and good enough for overhead retail-store cameras where motion is
mostly perpendicular to the lens.

For denser scenes or robust re-identification after occlusions, swap
this out for ByteTrack or BoT-SORT in production (the ingest API is
unchanged — only the tracker implementation differs).
"""

import math
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Dict, List, Tuple


@dataclass
class Track:
    track_id: int
    centroid: Tuple[int, int]
    last_seen_frame: int
    disappeared: int = 0
    history: List[Tuple[int, int]] = field(default_factory=list)
    zone_id: str = None


class CentroidTracker:
    """Track objects across frames by centroid association."""

    def __init__(self, max_distance: int = 60, max_disappeared: int = 30,
                 min_history: int = 3):
        self.next_id = 1
        self.tracks: Dict[int, Track] = OrderedDict()
        self.max_distance = max_distance
        self.max_disappeared = max_disappeared
        self.min_history = min_history  # discard flickering detections

    def update(self, detections: List[Tuple[int, int]], frame_idx: int,
               zone_resolver=None) -> Dict[int, Track]:
        """
        Update tracker with new detections for a frame.

        `detections`: list of (cx, cy) centroids from the detector.
        `frame_idx`:  monotonic frame counter.
        `zone_resolver`: optional fn(cx, cy) -> zone_id str.

        Returns the current active tracks dict {id: Track}.
        """
        # No detections -> mark all as disappeared one more frame
        if len(detections) == 0:
            for tid in list(self.tracks.keys()):
                self.tracks[tid].disappeared += 1
                if self.tracks[tid].disappeared > self.max_disappeared:
                    del self.tracks[tid]
            return self.tracks

        # If we have no existing tracks, register all detections
        if len(self.tracks) == 0:
            for (cx, cy) in detections:
                self._register(cx, cy, frame_idx, zone_resolver)
            return self.tracks

        # Otherwise, match detections to existing tracks via greedy nearest
        # (small N — O(N*M) is fine for retail overhead views)
        used_tracks = set()
        used_dets = set()
        pairs = []
        for tid, track in self.tracks.items():
            for di, (cx, cy) in enumerate(detections):
                d = math.hypot(cx - track.centroid[0], cy - track.centroid[1])
                if d <= self.max_distance:
                    pairs.append((d, tid, di))
        pairs.sort(key=lambda p: p[0])

        for d, tid, di in pairs:
            if tid in used_tracks or di in used_dets:
                continue
            self._update_track(tid, detections[di], frame_idx, zone_resolver)
            used_tracks.add(tid)
            used_dets.add(di)

        # Any unused detections -> new tracks
        for di, (cx, cy) in enumerate(detections):
            if di in used_dets:
                continue
            self._register(cx, cy, frame_idx, zone_resolver)

        # Any unused tracks -> disappeared
        for tid in list(self.tracks.keys()):
            if tid not in used_tracks:
                self.tracks[tid].disappeared += 1
                if self.tracks[tid].disappeared > self.max_disappeared:
                    del self.tracks[tid]

        return self.tracks

    def _register(self, cx, cy, frame_idx, zone_resolver):
        zone_id = zone_resolver(cx, cy) if zone_resolver else None
        self.tracks[self.next_id] = Track(
            track_id=self.next_id,
            centroid=(cx, cy),
            last_seen_frame=frame_idx,
            zone_id=zone_id,
            history=[(cx, cy)],
        )
        self.next_id += 1

    def _update_track(self, tid, centroid, frame_idx, zone_resolver):
        t = self.tracks[tid]
        t.centroid = centroid
        t.last_seen_frame = frame_idx
        t.disappeared = 0
        t.history.append(centroid)
        if len(t.history) > 100:
            t.history = t.history[-100:]
        if zone_resolver:
            new_zone = zone_resolver(*centroid)
            if new_zone != t.zone_id:
                t.zone_id = new_zone
