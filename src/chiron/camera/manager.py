"""Unified camera manager selecting MockCamera, OpenCVCamera, or PiCamera2Driver."""

from __future__ import annotations

import importlib.util
import platform
from collections.abc import Callable
from typing import Any

from chiron.camera.interfaces import CameraFrame, CameraInterface
from chiron.camera.mock_camera import MockCamera
from chiron.camera.opencv_camera import OpenCVCamera
from chiron.camera.picamera2_driver import PiCamera2Driver
from chiron.core.config_loader import CameraHardwareConfig
from chiron.core.schemas import CameraDefect


class CameraManager(CameraInterface):
    """Facade wrapping MockCamera, OpenCVCamera, and PiCamera2Driver cleanly."""

    def __init__(
        self,
        mode: str = "mock",
        camera_config: CameraHardwareConfig | None = None,
        capture_factory: Callable[[int], Any] | None = None,
        picam_factory: Callable[[], Any] | None = None,
    ) -> None:
        if mode not in ("mock", "opencv", "picamera2", "auto"):
            raise ValueError(
                f"Unsupported camera mode '{mode}'; expected mock, opencv, picamera2, or auto"
            )

        width = camera_config.width if camera_config else 640
        height = camera_config.height if camera_config else 480
        fps = camera_config.fps if camera_config else 30
        device_index = camera_config.device_index if camera_config else 0

        resolved_mode = mode
        if mode == "auto":
            preferred = camera_config.preferred_backend if camera_config else "auto"
            if preferred in ("opencv", "picamera2", "mock"):
                resolved_mode = preferred
            elif picam_factory is not None or (
                platform.system().lower() == "linux"
                and importlib.util.find_spec("picamera2") is not None
            ):
                resolved_mode = "picamera2"
            else:
                resolved_mode = "opencv"

        self._mode = resolved_mode
        self._device_index = device_index
        self._mock_cam: MockCamera | None = None
        if resolved_mode == "mock":
            self._mock_cam = MockCamera(width=width, height=height)
            self._driver: CameraInterface = self._mock_cam
        elif resolved_mode == "picamera2":
            self._driver = PiCamera2Driver(
                width=width,
                height=height,
                fps=fps,
                picam_factory=picam_factory,
            )
        else:
            self._driver = OpenCVCamera(
                device_index=device_index,
                width=width,
                height=height,
                fps=fps,
                capture_factory=capture_factory,
            )

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def device_index(self) -> int:
        return self._device_index

    @property
    def name(self) -> str:
        return self._driver.name

    @property
    def is_mock(self) -> bool:
        return self._driver.is_mock

    def open(self) -> None:
        self._driver.open()

    def close(self) -> None:
        self._driver.close()

    def read_frame(self) -> CameraFrame:
        return self._driver.read_frame()

    def health_check(self) -> bool:
        return self._driver.health_check()

    def set_defect(self, defect: CameraDefect) -> None:
        if self._mock_cam is not None:
            self._mock_cam.set_defect(defect)

    def get_defect(self) -> CameraDefect:
        if self._mock_cam is not None:
            return self._mock_cam.get_defect()
        return CameraDefect.NONE
