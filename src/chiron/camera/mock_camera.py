"""Synthetic camera implementation for offline PC and CI testing."""

import numpy as np

from chiron.camera.interfaces import CameraFrame, CameraInterface
from chiron.core.schemas import CameraDefect, utc_now

__all__ = ["CameraDefect", "MockCamera"]


class MockCamera(CameraInterface):
    """Generates deterministic synthetic frames and controllable quality-gate defects."""

    def __init__(self, width: int = 640, height: int = 480) -> None:
        self._width = width
        self._height = height
        self._opened = False
        self._defect = CameraDefect.NONE

    @property
    def name(self) -> str:
        return "MockCamera"

    @property
    def is_mock(self) -> bool:
        return True

    def open(self) -> None:
        self._opened = True

    def close(self) -> None:
        self._opened = False

    def health_check(self) -> bool:
        return self._opened

    def set_defect(self, defect: CameraDefect) -> None:
        self._defect = defect

    def get_defect(self) -> CameraDefect:
        return self._defect

    def read_frame(self) -> CameraFrame:
        if not self._opened:
            raise RuntimeError("MockCamera must be opened before calling read_frame")

        if self._defect == CameraDefect.DARK:
            base_val = 22
            face_detected = True
            yaw_deg, pitch_deg, roll_deg, motion_px = 1.0, 0.5, 0.0, 1.0
        elif self._defect == CameraDefect.NO_FACE:
            base_val = 132
            face_detected = False
            yaw_deg, pitch_deg, roll_deg, motion_px = 0.0, 0.0, 0.0, 1.0
        elif self._defect == CameraDefect.TILTED:
            base_val = 135
            face_detected = True
            yaw_deg, pitch_deg, roll_deg, motion_px = 28.0, 24.0, 19.0, 1.5
        elif self._defect == CameraDefect.HIGH_MOTION:
            base_val = 135
            face_detected = True
            yaw_deg, pitch_deg, roll_deg, motion_px = 2.0, 1.0, 0.5, 24.0
        else:
            base_val = 136
            face_detected = True
            yaw_deg, pitch_deg, roll_deg, motion_px = 1.5, -1.0, 0.5, 1.1

        frame = np.full((self._height, self._width, 3), base_val, dtype=np.uint8)
        # Add subtle facial silhouette box when a face is present for visual smoke checks
        if face_detected:
            cy, cx = self._height // 2, self._width // 2
            rh, rw = max(10, self._height // 5), max(10, self._width // 7)
            frame[cy - rh : cy + rh, cx - rw : cx + rw] = min(255, base_val + 25)

        luma_mean = float(frame.mean())
        return CameraFrame(
            frame_rgb=frame,
            width=self._width,
            height=self._height,
            timestamp_utc=utc_now(),
            luma_mean=luma_mean,
            metadata={
                "defect": self._defect.value,
                "face_detected": face_detected,
                "yaw_deg": yaw_deg,
                "pitch_deg": pitch_deg,
                "roll_deg": roll_deg,
                "motion_px": motion_px,
            },
        )
