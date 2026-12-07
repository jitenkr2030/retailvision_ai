"""
Computer vision detector — real OpenCV implementation.

Pipeline per frame:
    1. Optional resize for performance
    2. Background subtraction (MOG2) — separates moving foreground from
       static store background
    3. Morphological opening + closing to denoise the foreground mask
    4. Contour extraction — bounding boxes for each moving blob
    5. Filter by area / aspect ratio — drop tiny blobs and huge ones
    6. Optional HOG person-detector refinement — when the camera angle
       shows people upright, validate the blob with the HoG SVM

The output is a list of (cx, cy, w, h) detections per frame.

This is intentionally a CPU-friendly default. For higher accuracy at
the cost of a GPU, swap `_detect_mog2_contours` for a YOLOv8 inference
call — the tracker and ingest interfaces stay identical.
"""

from dataclasses import dataclass
from typing import List, Tuple

import cv2
import numpy as np


@dataclass
class Detection:
    cx: int
    cy: int
    x: int
    y: int
    w: int
    h: int
    area: float


class MotionDetector:
    """MOG2 background subtraction + contour-based moving-blob detector."""

    def __init__(self,
                 min_area: int = 600,
                 max_area: int = 60000,
                 learn_rate: float = 0.01,
                 morph_size: int = 5,
                 resize_to: Tuple[int, int] = None,
                 use_hog: bool = False):
        self.min_area = min_area
        self.max_area = max_area
        self.resize_to = resize_to
        self.use_hog = use_hog

        # Background subtractor — MOG2 with shadow detection off
        self.bg = cv2.createBackgroundSubtractorMOG2(
            history=500, varThreshold=40, detectShadows=False,
        )
        self.kernel = cv2.getStructuringElement(
            cv2.MORPH_ELLIPSE, (morph_size, morph_size),
        )
        self.learn_rate = learn_rate

        # Optional HOG person detector ( Dalal & Triggs, OpenCV built-in )
        self.hog = None
        if use_hog:
            self.hog = cv2.HOGDescriptor()
            self.hog.setSVMDetector(cv2.HOGDescriptor_getDefaultPeopleDetector())

    def detect(self, frame: np.ndarray) -> List[Detection]:
        """Return list of person-like detections in `frame`."""
        if frame is None or frame.size == 0:
            return []
        if self.resize_to:
            frame = cv2.resize(frame, self.resize_to)

        # 1. Foreground mask
        mask = self.bg.apply(frame, learningRate=self.learn_rate)

        # 2. Denoise
        mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, self.kernel)
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, self.kernel)

        # 3. Contours
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL,
                                       cv2.CHAIN_APPROX_SIMPLE)
        detections = []
        for c in contours:
            area = cv2.contourArea(c)
            if area < self.min_area or area > self.max_area:
                continue
            x, y, w, h = cv2.boundingRect(c)
            aspect = w / max(1, h)
            # People in overhead view are roughly square-ish or taller than wide
            if aspect > 3.0 or aspect < 0.2:
                continue
            cx, cy = x + w // 2, y + h // 2

            # Optional HoG refinement — only when camera shows upright people
            if self.hog is not None:
                pad = 8
                roi = frame[max(0, y - pad):y + h + pad,
                            max(0, x - pad):x + w + pad]
                if roi.size == 0:
                    continue
                roi = cv2.resize(roi, (64, 128))
                rects, _ = self.hog.detect(roi, winStride=(8, 8), padding=(4, 4))
                if len(rects) == 0:
                    continue

            detections.append(Detection(
                cx=cx, cy=cy, x=x, y=y, w=w, h=h, area=float(area),
            ))
        return detections


def draw_detections(frame: np.ndarray, detections: List[Detection],
                    tracks=None) -> np.ndarray:
    """Annotate frame with detection boxes + track IDs (for live view)."""
    out = frame.copy()
    for d in detections:
        cv2.rectangle(out, (d.x, d.y), (d.x + d.w, d.y + d.h), (0, 255, 0), 2)
        cv2.circle(out, (d.cx, d.cy), 4, (0, 200, 255), -1)
    if tracks:
        for tid, t in tracks.items():
            cv2.putText(out, f"#{tid}", (t.centroid[0] - 10, t.centroid[1] - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.5, (255, 255, 0), 1)
    return out
