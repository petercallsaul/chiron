"""Lazy-import Raspberry Pi CSI camera driver backed by `picamera2`."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import numpy as np

from chiron.camera.interfaces import CameraFrame, CameraInterface
from chiron.camera.opencv_camera import CameraIOError
from chiron.core.schemas import utc_now


class PiCamera2Driver(CameraInterface):
    """Raspberry Pi 4 CSI camera driver that keeps Windows imports safe."""

    def __init__(
        self,
        *,
        width: int = 640,
        height: int = 480,
        fps: int = 30,
        picam_factory: Callable[[], Any] | None = None,
    ) -> None:
        self._width = int(width)
        self._height = int(height)
        self._fps = int(fps)
        self._picam_factory = picam_factory
        self._picam: Any | None = None
        self._opened = False

    @property
    def name(self) -> str:
        return "PiCamera2Driver"

    @property
    def is_mock(self) -> bool:
        return False

    def open(self) -> None:
        if self._opened and self._picam is not None:
            return
        try:
            if self._picam_factory is not None:
                picam = self._picam_factory()
            else:
                from picamera2 import Picamera2  # type: ignore[import-not-found]

                picam = Picamera2()
        except Exception as exc:
            raise CameraIOError(
                f"PiCamera2 unavailable (install python3-picamera2 on Raspberry Pi): {exc}"
            ) from exc

        try:
            config = picam.create_preview_configuration(
                main={"format": "RGB888", "size": (self._width, self._height)}
            )
            picam.configure(config)
            picam.start()
        except Exception as exc:
            try:
                picam.close()
            finally:
                self._picam = None
            raise CameraIOError(f"Failed to start PiCamera2 stream: {exc}") from exc

        self._picam = picam
        self._opened = True

    def close(self) -> None:
        self._opened = False
        if self._picam is not None:
            try:
                if hasattr(self._picam, "stop"):
                    self._picam.stop()
                if hasattr(self._picam, "close"):
                    self._picam.close()
            finally:
                self._picam = None

    def health_check(self) -> bool:
        return self._opened and self._picam is not None

    def read_frame(self) -> CameraFrame:
        if not self.health_check():
            raise CameraIOError("PiCamera2Driver must be opened before calling read_frame()")
        arr = np.asarray(self._picam.capture_array(), dtype=np.uint8)
        if arr.ndim != 3 or arr.shape[2] < 3:
            raise CameraIOError(f"Unexpected PiCamera2 frame shape: {arr.shape}")
        frame_rgb = arr[:, :, :3]
        height, width = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])
        return CameraFrame(
            frame_rgb=frame_rgb,
            width=width,
            height=height,
            timestamp_utc=utc_now(),
            luma_mean=float(frame_rgb.mean()),
            metadata={"backend": "picamera2"},
        )
