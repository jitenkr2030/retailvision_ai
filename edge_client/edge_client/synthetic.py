"""
Synthetic video source — generates frames that look like an overhead
store-entrance camera view with simulated people walking through.

Used for:
    - Local testing without an actual CCTV camera
    - Demoing the full pipeline in a sandbox without hardware
    - CI / regression tests for the tracker + detector

In production this is replaced by `cv2.VideoCapture("rtsp://...")`.
"""

import math
import random
from dataclasses import dataclass, field
from typing import List, Tuple

import cv2
import numpy as np


@dataclass
class Walker:
    x: float
    y: float
    vx: float
    vy: float
    color: Tuple[int, int, int]
    size: int
    direction: str  # 'in' or 'out'
    age: int = 0
    max_age: int = 60


class SyntheticStoreCamera:
    """Simulated overhead camera pointing at a store entrance.

    The scene has a floor, a doorway at the top of the frame, shelves on
    the sides, and a steady stream of synthetic walkers crossing a
    virtual tripwire at y=tripwire_y.
    """

    def __init__(self, width=640, height=480, fps=15, seed=42,
                 arrival_rate=0.18):
        self.width = width
        self.height = height
        self.fps = fps
        self.rng = random.Random(seed)
        self.arrival_rate = arrival_rate
        self.walkers: List[Walker] = []
        self.frame_idx = 0
        self.tripwire_y = height // 2

        # Static background (floor + shelves + door)
        self.bg = self._make_background()

    def _make_background(self) -> np.ndarray:
        bg = np.full((self.height, self.width, 3), 70, dtype=np.uint8)
        # Floor gradient
        for y in range(self.height):
            shade = 60 + int(40 * (y / self.height))
            bg[y, :] = (shade, shade, shade + 10)
        # Shelves left + right
        cv2.rectangle(bg, (0, 0), (60, self.height), (40, 50, 60), -1)
        cv2.rectangle(bg, (self.width - 60, 0), (self.width, self.height),
                      (40, 50, 60), -1)
        # Door at top
        cv2.rectangle(bg, (self.width // 2 - 80, 0),
                      (self.width // 2 + 80, 20), (20, 30, 40), -1)
        # Tripwire
        cv2.line(bg, (0, self.tripwire_y), (self.width, self.tripwire_y),
                 (50, 60, 80), 1)
        return bg

    def _spawn_walker(self):
        direction = 'in' if self.rng.random() < 0.6 else 'out'
        if direction == 'in':
            # enter from the top door
            x = self.rng.uniform(self.width / 2 - 60, self.width / 2 + 60)
            y = 10
            vy = self.rng.uniform(2.0, 4.0)
            vx = self.rng.uniform(-1.0, 1.0)
        else:
            # exit from the bottom
            x = self.rng.uniform(80, self.width - 80)
            y = self.height - 10
            vy = self.rng.uniform(-4.0, -2.0)
            vx = self.rng.uniform(-1.0, 1.0)
        color = (
            self.rng.randint(80, 220),
            self.rng.randint(80, 220),
            self.rng.randint(80, 220),
        )
        size = self.rng.randint(22, 34)
        self.walkers.append(Walker(
            x=x, y=y, vx=vx, vy=vy, color=color, size=size, direction=direction,
            max_age=int(self.rng.uniform(40, 80)),
        ))

    def read(self):
        """Generate the next frame. Returns (success, frame)."""
        # Advance walkers
        for w in self.walkers:
            w.x += w.vx
            w.y += w.vy
            w.age += 1
            # mild jitter
            w.vx += self.rng.uniform(-0.2, 0.2)
            w.vx = max(-2.0, min(2.0, w.vx))
        # Drop expired / off-frame walkers
        self.walkers = [w for w in self.walkers
                        if 0 < w.x < self.width and 0 < w.y < self.height
                        and w.age < w.max_age]

        # Spawn new walkers
        if self.rng.random() < self.arrival_rate:
            self._spawn_walker()

        # Compose frame
        frame = self.bg.copy()
        for w in self.walkers:
            cv2.circle(frame, (int(w.x), int(w.y)), w.size, w.color, -1)
            # little head
            cv2.circle(frame, (int(w.x), int(w.y) - w.size + 6),
                       max(3, w.size // 3), (220, 200, 180), -1)

        # HUD
        cv2.putText(frame, f"frame {self.frame_idx}", (10, 30),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
        cv2.putText(frame, f"walkers {len(self.walkers)}", (10, 55),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 1)

        self.frame_idx += 1
        return True, frame

    def release(self):
        pass

    def isOpened(self):
        return True
