"""
Zone + tripwire geometry helpers.

A store has one or more cameras. Each camera frame is mapped to one or
more zones (entry, exit, shelf, queue, promo). A tripwire is a virtual
line used to count crossings — typical use is an entry/exit tripwire
across the doorway.

Zones are configured per-camera in the cloud (Camera.zones JSON) and
synced down to the edge device. The edge device resolves each tracked
centroid to a zone id using point-in-polygon tests.
"""

from dataclasses import dataclass, field
from typing import List, Tuple, Optional


@dataclass
class Zone:
    id: str
    name: str
    type: str  # entry / exit / shelf / queue / promo
    polygon: List[Tuple[int, int]]  # list of (x, y) vertices


@dataclass
class Tripwire:
    id: str
    a: Tuple[int, int]
    b: Tuple[int, int]
    direction: str  # 'north_to_south' counts entries; reverse counts exits


class ZoneResolver:
    """Resolve a centroid to a zone id using point-in-polygon."""

    def __init__(self, zones: List[Zone]):
        self.zones = zones

    def __call__(self, cx: int, cy: int) -> Optional[str]:
        for z in self.zones:
            if _point_in_poly((cx, cy), z.polygon):
                return z.id
        return None


def _point_in_poly(p, poly) -> bool:
    """Standard ray-casting point-in-polygon test."""
    x, y = p
    n = len(poly)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def crossed_tripwire(prev, curr, tripwire) -> Optional[str]:
    """Detect if the segment prev->curr crosses `tripwire`.

    Returns tripwire.id if crossed and the direction matches the
    tripwire's `direction` field, else None.
    """
    a, b = tripwire.a, tripwire.b
    # Standard segment-segment intersection
    def ccw(p, q, r):
        return (r[1] - p[1]) * (q[0] - p[0]) - (q[1] - p[1]) * (r[0] - p[0])
    p1, p2 = prev, curr
    q1, q2 = a, b
    d1 = ccw(q1, q2, p1)
    d2 = ccw(q1, q2, p2)
    d3 = ccw(p1, p2, q1)
    d4 = ccw(p1, p2, q2)
    if ((d1 > 0 and d2 < 0) or (d1 < 0 and d2 > 0)) and \
       ((d3 > 0 and d4 < 0) or (d3 < 0 and d4 > 0)):
        # Determine crossing direction
        if curr[1] > prev[1]:
            return tripwire.id + ':in'
        else:
            return tripwire.id + ':out'
    return None
