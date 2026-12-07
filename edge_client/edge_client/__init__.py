"""
RetailVision AI — Edge Device Client
=====================================

Real, working on-premise AI edge device client. This is the code that
runs inside a retailer's shop, connects to existing CCTV / IP cameras
via RTSP / ONVIF, processes video locally with OpenCV computer vision,
and pushes only anonymized, aggregated events to the cloud SaaS
platform.

Pipeline:
    1. Source:        RTSP stream / video file / synthetic test source
    2. Frame grab:    OpenCV VideoCapture (one frame per `frame_interval`)
    3. Detection:     background subtraction (MOG2) + contour extraction
                      + optional HOG person detector refinement
    4. Tracking:      centroid-based multi-object tracker with track ID
    5. Zones:         virtual tripwires + zone polygons (entry/exit/shelf)
    6. Events:        entry/exit, zone enter/leave, queue length, dwell
    7. Anonymization: events carry only an opaque visitor_token hash,
                      never any image, faceprint or identifying data
    8. Push:          HTTPS POST to cloud /api/ingest/ with org API key

Run standalone on an edge device:
    pip install opencv-python numpy requests
    export RV_API_URL=https://your-app.example.com
    export RV_API_KEY=rv_xxxxx
    python -m edge_client --camera rtsp://user:pass@192.168.1.10/stream

Run in sandbox/demo mode with a synthetic video source:
    python -m edge_client --synthetic --store-id 1

The client is framework-agnostic and has zero Django dependencies, so it
can be deployed to a Raspberry Pi / Jetson / mini-PC without installing
the full SaaS stack.
"""

__version__ = "1.0.0"
