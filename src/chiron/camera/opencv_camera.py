"""Cross-platform OpenCV camera driver for Windows webcams and Raspberry Pi USB cameras."""

from __future__ import annotations

import os
import threading
import time
from collections.abc import Callable
from typing import Any

from chiron.camera.interfaces import CameraFrame, CameraInterface
from chiron.core.schemas import utc_now


class CameraIOError(RuntimeError):
    """Raised when a camera device cannot be opened, configured, or read."""


class OpenCVCamera(CameraInterface):
    """Universal webcam backend backed by OpenCV VideoCapture with background frame draining."""

    def __init__(
        self,
        *,
        device_index: int = 0,
        width: int = 640,
        height: int = 480,
        fps: int = 30,
        capture_factory: Callable[[int], Any] | None = None,
    ) -> None:
        self._device_index = int(device_index)
        self._width = int(width)
        self._height = int(height)
        self._fps = int(fps)
        self._capture_factory = capture_factory
        self._capture: Any | None = None
        self._cv2: Any | None = None
        self._lock = threading.Lock()
        self._stop_event = threading.Event()
        self._worker_thread: threading.Thread | None = None
        self._latest_frame: CameraFrame | None = None

    @property
    def name(self) -> str:
        return f"OpenCVCamera({self._device_index})"

    @property
    def is_mock(self) -> bool:
        return False

    def _import_cv2(self) -> Any:
        if self._cv2 is None:
            import cv2

            self._cv2 = cv2
        return self._cv2

    def _convert_bgr(self, frame_bgr: Any) -> CameraFrame:
        cv2 = self._import_cv2()
        if frame_bgr.ndim == 2:
            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_GRAY2RGB)
        else:
            frame_rgb = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)

        height, width = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])
        # Fast subsampled mean (64x faster than scanning full multi-megapixel buffer)
        luma_mean = float(frame_rgb[::8, ::8].mean()) if frame_rgb.size > 0 else 0.0
        return CameraFrame(
            frame_rgb=frame_rgb,
            width=width,
            height=height,
            timestamp_utc=utc_now(),
            luma_mean=luma_mean,
            metadata={"backend": "opencv", "device_index": self._device_index},
        )

    def _capture_loop(self) -> None:
        """Background thread continuously draining frames to prevent OS / DirectShow FIFO lag."""
        while not self._stop_event.is_set():
            cap = self._capture
            if cap is None or not cap.isOpened():
                break
            try:
                ok, frame_bgr = cap.read()
                if ok and frame_bgr is not None:
                    cam_frame = self._convert_bgr(frame_bgr)
                    with self._lock:
                        self._latest_frame = cam_frame
                else:
                    time.sleep(0.002)
            except Exception:
                time.sleep(0.005)

    def open(self) -> None:
        if self._capture is not None and self.health_check():
            return
        cv2 = self._import_cv2()
        if self._capture_factory is not None:
            cap = self._capture_factory(self._device_index)
        elif os.name == "nt":
            cap = cv2.VideoCapture(self._device_index, cv2.CAP_DSHOW)
            if not cap.isOpened():
                cap.release()
                cap = cv2.VideoCapture(self._device_index)
        else:
            cap = cv2.VideoCapture(self._device_index)

        if cap is None or not cap.isOpened():
            if cap is not None:
                cap.release()
            raise CameraIOError(f"Failed to open OpenCV camera index {self._device_index}")

        # Request MJPG mode on Windows DirectShow to unlock high frame rate (30 FPS) without USB bus choke
        if os.name == "nt":
            try:
                cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
            except Exception:
                pass

        cap.set(cv2.CAP_PROP_FRAME_WIDTH, float(self._width))
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, float(self._height))
        cap.set(cv2.CAP_PROP_FPS, float(self._fps))
        try:
            cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
        except Exception:
            pass
        self._capture = cap

        # Verify initial frame capture
        ok, frame_bgr = cap.read()
        if not ok or frame_bgr is None:
            self.close()
            raise CameraIOError(
                f"Failed to read initial frame from OpenCV camera index {self._device_index}"
            )
        initial_frame = self._convert_bgr(frame_bgr)
        with self._lock:
            self._latest_frame = initial_frame

        # Start non-blocking background frame reader thread
        self._stop_event.clear()
        self._worker_thread = threading.Thread(
            target=self._capture_loop,
            daemon=True,
            name=f"OpenCVCameraWorker-{self._device_index}",
        )
        self._worker_thread.start()

    def close(self) -> None:
        self._stop_event.set()
        if self._worker_thread is not None and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=0.35)
        self._worker_thread = None

        if self._capture is not None:
            try:
                self._capture.release()
            finally:
                self._capture = None
        with self._lock:
            self._latest_frame = None

    def health_check(self) -> bool:
        if self._capture is None or not bool(self._capture.isOpened()):
            return False
        if self._worker_thread is not None and not self._worker_thread.is_alive():
            return False
        return True

    def read_frame(self) -> CameraFrame:
        if not self.health_check():
            raise CameraIOError("OpenCVCamera must be opened before calling read_frame()")
        with self._lock:
            frame = self._latest_frame
        if frame is not None:
            return frame

        cv2 = self._import_cv2()
        ok, frame_bgr = self._capture.read()
        if not ok or frame_bgr is None:
            raise CameraIOError(f"Failed to read frame from OpenCVCamera({self._device_index})")
        return self._convert_bgr(frame_bgr)

