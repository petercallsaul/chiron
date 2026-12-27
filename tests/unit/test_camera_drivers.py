from pathlib import Path

import numpy as np
import pytest

from chiron.camera.manager import CameraManager
from chiron.camera.opencv_camera import CameraIOError, OpenCVCamera
from chiron.camera.picamera2_driver import PiCamera2Driver
from chiron.core.config_loader import load_hardware_pins_config
from chiron.core.schemas import CameraDefect


class _FakeVideoCapture:
    def __init__(self, frames: list[np.ndarray] | None = None, opened: bool = True) -> None:
        self._frames = list(frames or [])
        self._opened = opened
        self.props: dict[int, float] = {}
        self.released = False

    def isOpened(self) -> bool:
        return self._opened

    def set(self, prop_id: int, value: float) -> bool:
        self.props[prop_id] = value
        return True

    def read(self):
        if not self._opened or not self._frames:
            return False, None
        frame = self._frames.pop(0) if len(self._frames) > 1 else self._frames[0]
        return True, frame

    def release(self) -> None:
        self._opened = False
        self.released = True


def test_opencv_camera_converts_bgr_to_rgb_and_computes_luma():
    # Blue in BGR = [255, 0, 0] -> becomes Red=[0, 0, 255] in RGB
    bgr_frame = np.zeros((120, 160, 3), dtype=np.uint8)
    bgr_frame[:, :, 0] = 200
    bgr_frame[:, :, 1] = 100
    bgr_frame[:, :, 2] = 50
    fake_cap = _FakeVideoCapture(frames=[bgr_frame])

    cam = OpenCVCamera(width=160, height=120, capture_factory=lambda _: fake_cap)
    cam.open()
    assert cam.is_mock is False
    assert cam.health_check() is True

    frame = cam.read_frame()
    assert frame.width == 160
    assert frame.height == 120
    assert frame.frame_rgb[0, 0].tolist() == [50, 100, 200]
    assert frame.luma_mean == pytest.approx(float(frame.frame_rgb.mean()), abs=1e-4)

    cam.close()
    assert fake_cap.released is True
    assert cam.health_check() is False


def test_opencv_camera_raises_camera_io_error_when_device_missing():
    closed_cap = _FakeVideoCapture(opened=False)
    cam = OpenCVCamera(device_index=9, capture_factory=lambda _: closed_cap)
    with pytest.raises(CameraIOError):
        cam.open()


def test_picamera2_driver_raises_clean_error_when_unavailable_on_pc():
    def _missing_picam():
        raise ImportError("picamera2 is Raspberry Pi OS only")

    cam = PiCamera2Driver(picam_factory=_missing_picam)
    with pytest.raises(CameraIOError):
        cam.open()


def test_camera_manager_switches_between_mock_and_opencv(hardware_pins_path: Path):
    pins = load_hardware_pins_config(hardware_pins_path)
    mgr = CameraManager(mode="mock", camera_config=pins.camera)
    mgr.open()
    mgr.set_defect(CameraDefect.DARK)
    dark_frame = mgr.read_frame()
    assert mgr.is_mock is True
    assert dark_frame.luma_mean < 40.0
    mgr.close()

    bgr = np.full((64, 64, 3), 120, dtype=np.uint8)
    fake_cap = _FakeVideoCapture(frames=[bgr])
    hw_mgr = CameraManager(
        mode="opencv",
        camera_config=pins.camera,
        capture_factory=lambda _: fake_cap,
    )
    hw_mgr.open()
    assert hw_mgr.is_mock is False
    assert hw_mgr.read_frame().luma_mean == pytest.approx(120.0)
    hw_mgr.close()
