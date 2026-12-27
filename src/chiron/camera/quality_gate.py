"""C5 camera quality gate verifying face presence, lighting, frontal pose, and stillness."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING

import numpy as np

from chiron.camera.interfaces import CameraFrame
from chiron.core.config_loader import QualityGateConfig
from chiron.core.schemas import QualityGateStatus

if TYPE_CHECKING:
    from chiron.camera.face_metrics import FaceLandmarkResult


def estimate_frame_motion_px(
    prev_frame: CameraFrame | None,
    curr_frame: CameraFrame,
    prev_center_px: tuple[float, float] | None = None,
    curr_center_px: tuple[float, float] | None = None,
) -> float:
    """Estimate apparent subject motion in pixels between consecutive frames."""
    if prev_center_px is not None and curr_center_px is not None:
        return float(
            math.hypot(curr_center_px[0] - prev_center_px[0], curr_center_px[1] - prev_center_px[1])
        )
    if prev_frame is not None and prev_frame.frame_rgb.shape == curr_frame.frame_rgb.shape:
        diff = np.abs(
            curr_frame.frame_rgb.astype(np.float32) - prev_frame.frame_rgb.astype(np.float32)
        )
        return float(min(60.0, float(np.mean(diff)) * 0.5))
    return 0.0


def evaluate_quality_gate(
    frame: CameraFrame,
    config: QualityGateConfig,
    detection: FaceLandmarkResult | None = None,
    prev_frame: CameraFrame | None = None,
    prev_center_px: tuple[float, float] | None = None,
) -> QualityGateStatus:
    """Check face detection, illumination, head alignment, and motion stability (C5)."""
    if detection is not None and not hasattr(detection, "face_detected"):
        detection = None
    meta = frame.metadata
    if detection is not None:
        face_detected = bool(detection.face_detected)
        confidence = float(detection.confidence)
        yaw_deg = float(detection.yaw_deg)
        pitch_deg = float(detection.pitch_deg)
        roll_deg = float(detection.roll_deg)
        curr_center = detection.face_center_px
    else:
        face_detected = bool(meta.get("face_detected", False))
        confidence = float(meta.get("confidence", 1.0 if face_detected else 0.0))
        yaw_deg = float(meta.get("yaw_deg", 0.0))
        pitch_deg = float(meta.get("pitch_deg", 0.0))
        roll_deg = float(meta.get("roll_deg", 0.0))
        curr_center = None

    if "motion_px" in meta:
        motion_px = float(meta["motion_px"])
    else:
        motion_px = estimate_frame_motion_px(
            prev_frame,
            frame,
            prev_center_px=prev_center_px,
            curr_center_px=curr_center,
        )

    guidance: list[str] = []
    if not face_detected:
        guidance.append("Center your face in front of the camera")
    elif confidence < config.min_face_confidence:
        guidance.append("Improve framing: face detection confidence is too low")

    luma_raw = float(frame.luma_mean) if math.isfinite(frame.luma_mean) else 0.0
    luma = max(0.0, min(255.0, luma_raw))
    if luma < config.min_luma:
        guidance.append("Increase lighting: scene is too dark")
    elif luma > config.max_luma:
        guidance.append("Reduce direct glare: scene is overexposed")

    safe_yaw = float(yaw_deg) if math.isfinite(yaw_deg) else 0.0
    safe_pitch = float(pitch_deg) if math.isfinite(pitch_deg) else 0.0
    safe_roll = float(roll_deg) if math.isfinite(roll_deg) else 0.0
    safe_motion = max(0.0, float(motion_px)) if math.isfinite(motion_px) else 0.0

    if (
        abs(safe_yaw) > config.max_yaw_deg
        or abs(safe_pitch) > config.max_pitch_deg
        or abs(safe_roll) > config.max_roll_deg
    ):
        guidance.append("Hold head upright and look straight at the camera")

    if safe_motion > config.max_motion_px:
        guidance.append("Hold still while camera stabilizes")

    return QualityGateStatus(
        passed=len(guidance) == 0,
        face_detected=face_detected,
        luma=round(luma, 2),
        yaw_deg=round(safe_yaw, 2),
        pitch_deg=round(safe_pitch, 2),
        roll_deg=round(safe_roll, 2),
        motion_px=round(safe_motion, 2),
        guidance_messages=guidance,
    )
