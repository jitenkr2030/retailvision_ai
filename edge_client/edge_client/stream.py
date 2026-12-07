"""
Tiny single-frame MJPEG streamer.

The edge device serves the latest annotated frame on
http://localhost:PORT/ as a multipart/x-mixed-replace MJPEG stream that
any <img> tag in a browser can render directly.

This is the standard trick used by IP camera relays — no WebSocket
needed, no JavaScript required on the browser side.
"""

import socket
import threading
import time
from typing import Optional

import cv2


class MJpegServer:
    """Single-boundary MJPEG server on localhost."""

    def __init__(self, port: int, host: str = "0.0.0.0"):
        self.port = port
        self.host = host
        self._frame: Optional[bytes] = None
        self._lock = threading.Lock()
        self._stop = False
        self._thread: Optional[threading.Thread] = None

    def set_frame(self, frame_bgr):
        ok, buf = cv2.imencode(".jpg", frame_bgr, [int(cv2.IMWRITE_JPEG_QUALITY), 70])
        if not ok:
            return
        with self._lock:
            self._frame = buf.tobytes()

    def start(self):
        self._thread = threading.Thread(target=self._serve, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop = True

    def _serve(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.host, self.port))
        srv.listen(8)
        srv.settimeout(0.5)
        while not self._stop:
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            threading.Thread(target=self._handle, args=(conn,), daemon=True).start()

    def _handle(self, conn):
        try:
            conn.sendall(
                b"HTTP/1.1 200 OK\r\n"
                b"Content-Type: multipart/x-mixed-replace; boundary=rvframe\r\n"
                b"Cache-Control: no-cache, private\r\n"
                b"Pragma: no-cache\r\n\r\n"
            )
            while not self._stop:
                with self._lock:
                    frame = self._frame
                if frame is None:
                    time.sleep(0.05)
                    continue
                conn.sendall(
                    b"--rvframe\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    b"Content-Length: " + str(len(frame)).encode() + b"\r\n\r\n" +
                    frame + b"\r\n"
                )
                time.sleep(1.0 / 15)
        except (BrokenPipeError, ConnectionResetError):
            pass
        finally:
            try:
                conn.close()
            except Exception:
                pass
