"""Unit tests for live PC/Pi webcam & MediaPipe diagnostic probe."""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pytest

from chiron.camera.face_metrics import FaceLandmarkResult
from chiron.camera.hands_tremor import HandLandmarkResult
from chiron.camera.interfaces import CameraFrame
from chiron.camera.opencv_camera import CameraIOError
from chiron.core.schemas import utc_now

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import verify_camera_live  # noqa: E402


class _StubCamera:
    def __init__(self, *, fail_open: bool = False) -> None:
        self._fail_open = fail_open
        self.opened = False
        self.closed = False
        self._idx = 0

    def open(self) -> None:
        if self._fail_open:
            raise CameraIOError("No physical camera device")
        self.opened = True

    def close(self) -> None:
        self.closed = True

    def read_frame(self) -> CameraFrame:
        self._idx += 1
        rgb = np.full((480, 640, 3), 130, dtype=np.uint8)
        return CameraFrame(
            frame_rgb=rgb,
            width=640,
            height=480,
            timestamp_utc=utc_now(),
            luma_mean=130.0,
        )


class _StubFaceBackend:
    def __init__(self) -> None:
        self.closed = False

    def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
        h, w = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])
        return FaceLandmarkResult(
            face_detected=True,
            confidence=0.95,
            yaw_deg=1.0,
            pitch_deg=2.0,
            roll_deg=0.5,
            face_center_px=(w * 0.5, h * 0.5),
        )

    def close(self) -> None:
        self.closed = True


class _StubHandBackend:
    def __init__(self) -> None:
        self.closed = False

    def detect(self, _frame_rgb: np.ndarray) -> HandLandmarkResult:
        return HandLandmarkResult(hand_detected=True, confidence=0.92)

    def close(self) -> None:
        self.closed = True


def test_probe_live_camera_reports_frames_and_landmark_status():
    cam = _StubCamera()
    face = _StubFaceBackend()
    hand = _StubHandBackend()

    summary = verify_camera_live.probe_live_camera(
        camera_index=0,
        duration_sec=0.12,
        camera_factory=lambda _idx: cam,
        face_backend=face,
        hand_backend=hand,
    )

    assert summary["camera_opened"] is True
    assert summary["frame_count"] >= 2
    assert summary["face_frames_detected"] >= 2
    assert summary["hand_frames_detected"] >= 2
    assert summary["quality_gate_passed_frames"] >= 2
    assert summary["mean_luma"] == pytest.approx(130.0, abs=1.0)
    assert summary["resolution"] == "640x480"
    assert summary["measured_fps"] > 0.0
    assert cam.closed is True
    assert face.closed is True
    assert hand.closed is True


def test_probe_live_camera_handles_open_failure_and_closes_backends():
    cam = _StubCamera(fail_open=True)
    face = _StubFaceBackend()
    hand = _StubHandBackend()

    summary = verify_camera_live.probe_live_camera(
        camera_index=9,
        duration_sec=0.1,
        camera_factory=lambda _idx: cam,
        face_backend=face,
        hand_backend=hand,
    )

    assert summary["camera_opened"] is False
    assert "No physical camera device" in summary["error"]
    assert cam.closed is True
    assert face.closed is True
    assert hand.closed is True
