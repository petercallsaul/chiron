from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

from chiron.camera.face_metrics import (
    EyeAlertnessTracker,
    FaceAlertnessPipeline,
    FaceLandmarkResult,
    compute_eye_aspect_ratio,
    compute_head_pose_and_chin_ratio,
    compute_mouth_aspect_ratio,
)
from chiron.camera.interfaces import CameraFrame
from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import utc_now


def _make_eye_points(vertical_gap: float) -> np.ndarray:
    # Standard 6-point eye polygon: left, top1, top2, right, bot2, bot1
    half = vertical_gap / 2.0
    return np.array(
        [
            [0.0, 0.0],
            [10.0, -half],
            [20.0, -half],
            [30.0, 0.0],
            [20.0, half],
            [10.0, half],
        ],
        dtype=np.float64,
    )


def _make_mouth_points(vertical_gap: float) -> np.ndarray:
    # 8-point mouth loop: left corner, 3 upper, right corner, 3 lower
    half = vertical_gap / 2.0
    return np.array(
        [
            [0.0, 0.0],
            [15.0, -half],
            [25.0, -half],
            [35.0, -half],
            [50.0, 0.0],
            [35.0, half],
            [25.0, half],
            [15.0, half],
        ],
        dtype=np.float64,
    )


def _make_synthetic_face_landmarks(
    *,
    eye_gap: float = 9.0,
    mouth_gap: float = 4.0,
    chin_drop: float = 90.0,
) -> np.ndarray:
    pts = np.zeros((468, 3), dtype=np.float64)
    # Place center near (320, 240)
    eye_half = eye_gap / 2.0
    # Left eye [33, 160, 158, 133, 153, 144]
    left_coords = [
        [240.0, 200.0, 0.0],
        [250.0, 200.0 - eye_half, 0.0],
        [260.0, 200.0 - eye_half, 0.0],
        [270.0, 200.0, 0.0],
        [260.0, 200.0 + eye_half, 0.0],
        [250.0, 200.0 + eye_half, 0.0],
    ]
    for idx, coord in zip((33, 160, 158, 133, 153, 144), left_coords, strict=True):
        pts[idx] = coord

    # Right eye [362, 385, 387, 263, 373, 380]
    right_coords = [
        [370.0, 200.0, 0.0],
        [380.0, 200.0 - eye_half, 0.0],
        [390.0, 200.0 - eye_half, 0.0],
        [400.0, 200.0, 0.0],
        [390.0, 200.0 + eye_half, 0.0],
        [380.0, 200.0 + eye_half, 0.0],
    ]
    for idx, coord in zip((362, 385, 387, 263, 373, 380), right_coords, strict=True):
        pts[idx] = coord

    # Nose tip (1), Chin (152), Mouth outer [61, 81, 13, 311, 291, 402, 14, 178]
    pts[1] = [320.0, 250.0, -25.0]
    pts[152] = [320.0, 250.0 + chin_drop, 0.0]
    mouth_half = mouth_gap / 2.0
    mouth_coords = [
        [290.0, 295.0, 0.0],
        [305.0, 295.0 - mouth_half, 0.0],
        [320.0, 295.0 - mouth_half, 0.0],
        [335.0, 295.0 - mouth_half, 0.0],
        [350.0, 295.0, 0.0],
        [335.0, 295.0 + mouth_half, 0.0],
        [320.0, 295.0 + mouth_half, 0.0],
        [305.0, 295.0 + mouth_half, 0.0],
    ]
    for idx, coord in zip((61, 81, 13, 311, 291, 402, 14, 178), mouth_coords, strict=True):
        pts[idx] = coord
    return pts


def test_ear_and_mar_geometry_formulas():
    open_ear = compute_eye_aspect_ratio(_make_eye_points(9.0))
    closed_ear = compute_eye_aspect_ratio(_make_eye_points(2.0))
    assert open_ear == pytest.approx(0.30, abs=1e-4)
    assert closed_ear == pytest.approx(2.0 / 30.0, abs=1e-4)
    assert open_ear > closed_ear

    neutral_mar = compute_mouth_aspect_ratio(_make_mouth_points(5.0))
    yawn_mar = compute_mouth_aspect_ratio(_make_mouth_points(40.0))
    assert neutral_mar == pytest.approx(0.10, abs=1e-4)
    assert yawn_mar == pytest.approx(0.80, abs=1e-4)


def test_chin_to_nose_ratio_drops_on_head_droop():
    upright = _make_synthetic_face_landmarks(chin_drop=140.0)
    drooped = _make_synthetic_face_landmarks(chin_drop=95.0)
    # Inter-ocular outer distance (33 to 263) = 400 - 240 = 160 px
    _, _, _, ratio_up = compute_head_pose_and_chin_ratio(upright, 640, 480)
    _, _, _, ratio_down = compute_head_pose_and_chin_ratio(drooped, 640, 480)
    assert ratio_up == pytest.approx(140.0 / 160.0, abs=0.05)
    assert ratio_down < ratio_up
    assert ratio_down < 0.78


def test_eye_alertness_tracker_counts_blinks_perclos_and_yawns(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path).eye_alertness
    tracker = EyeAlertnessTracker(cfg)
    t0 = utc_now()

    # 10 Hz sequence over 5 seconds = 50 frames:
    # Frames 10..11 (0.2s): normal blink
    # Frames 20..34 (1.5s): sustained yawn + droopy eyes -> triggers 1 yawn + higher PERCLOS
    for i in range(50):
        t = t0 + timedelta(milliseconds=100 * i)
        if i in (10, 11):
            ear, mar = 0.14, 0.15
        elif 20 <= i <= 34:
            ear, mar = 0.18, 0.80
        else:
            ear, mar = 0.31, 0.15
        tracker.update(
            ear=ear,
            mar=mar,
            head_pitch_deg=4.0,
            chin_nose_ratio=0.88,
            timestamp_utc=t,
            face_detected=True,
        )

    features = tracker.summary()
    assert features.yawn_count == 1
    assert features.perclos_pct == pytest.approx((17 / 50) * 100.0, abs=1.0)
    assert features.blink_rate_bpm > 0.0


def test_ear_closed_threshold_avoids_false_eye_closures_for_narrow_eyes(thresholds_path: Path):
    """EAR = 0.20 must be considered OPEN with threshold 0.19 (avoiding false closure flags)."""
    cfg = load_thresholds_config(thresholds_path).eye_alertness
    assert cfg.ear_closed_threshold == 0.19

    tracker = EyeAlertnessTracker(cfg)
    t0 = utc_now()

    # 30 frames with EAR = 0.20 (natural narrow eye aperture while reading/alert)
    for i in range(30):
        tracker.update(
            ear=0.20,
            mar=0.15,
            head_pitch_deg=2.0,
            chin_nose_ratio=0.90,
            timestamp_utc=t0 + timedelta(milliseconds=100 * i),
            face_detected=True,
        )

    summary = tracker.summary()
    assert summary.perclos_pct == 0.0
    assert summary.blink_rate_bpm == 0.0



class _StaticBackend:
    def __init__(self, landmarks: np.ndarray) -> None:
        self._landmarks = landmarks
        self.closed = False

    def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
        h, w = frame_rgb.shape[:2]
        yaw, pitch, roll, ratio = compute_head_pose_and_chin_ratio(self._landmarks, w, h)
        return FaceLandmarkResult(
            face_detected=True,
            confidence=0.96,
            landmarks_px=self._landmarks,
            yaw_deg=yaw,
            pitch_deg=pitch,
            roll_deg=roll,
            chin_nose_ratio=ratio,
            face_center_px=(w / 2.0, h / 2.0),
        )

    def close(self) -> None:
        self.closed = True


def test_face_alertness_pipeline_processes_frames_with_injected_backend(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    landmarks = _make_synthetic_face_landmarks(eye_gap=9.0, mouth_gap=4.0, chin_drop=140.0)
    backend = _StaticBackend(landmarks)
    pipeline = FaceAlertnessPipeline(cfg, backend=backend)

    frame = CameraFrame(
        frame_rgb=np.full((480, 640, 3), 130, dtype=np.uint8),
        width=640,
        height=480,
        timestamp_utc=utc_now(),
        luma_mean=130.0,
    )
    qg, features = pipeline.process_frame(frame)
    assert qg.passed is True
    assert features is not None
    assert features.ear == pytest.approx(0.30, abs=0.02)
    pipeline.close()
    assert backend.closed is True


def test_face_alertness_pipeline_keeps_head_droop_frames() -> None:
    """Head droop up to 45 deg with closed eyes must count toward PERCLOS (not dropped)."""
    from datetime import UTC, datetime, timedelta
    from pathlib import Path

    import numpy as np

    from chiron.camera.face_metrics import (
        LEFT_EYE_IDX,
        MOUTH_OUTER_IDX,
        RIGHT_EYE_IDX,
        FaceAlertnessPipeline,
        FaceLandmarkResult,
    )
    from chiron.camera.interfaces import CameraFrame
    from chiron.core.config_loader import load_thresholds_config

    class _DroopStub:
        def __init__(self, *, pitch_deg: float, yaw_deg: float = 1.0) -> None:
            self.pitch_deg = pitch_deg
            self.yaw_deg = yaw_deg

        def detect(self, _frame_rgb):
            pts = np.zeros((468, 3), dtype=np.float64)
            pts[list(LEFT_EYE_IDX)] = np.array(
                [
                    [100, 100, 0],
                    [105, 99.5, 0],
                    [115, 99.5, 0],
                    [120, 100, 0],
                    [115, 100.5, 0],
                    [105, 100.5, 0],
                ],
                dtype=np.float64,
            )
            pts[list(RIGHT_EYE_IDX)] = np.array(
                [
                    [160, 100, 0],
                    [165, 99.5, 0],
                    [175, 99.5, 0],
                    [180, 100, 0],
                    [175, 100.5, 0],
                    [165, 100.5, 0],
                ],
                dtype=np.float64,
            )
            pts[list(MOUTH_OUTER_IDX)] = np.array(
                [
                    [125, 150, 0],
                    [135, 148, 0],
                    [145, 148, 0],
                    [155, 150, 0],
                    [145, 152, 0],
                    [135, 152, 0],
                    [130, 150, 0],
                    [150, 150, 0],
                ],
                dtype=np.float64,
            )
            return FaceLandmarkResult(
                face_detected=True,
                confidence=0.95,
                landmarks_px=pts,
                yaw_deg=self.yaw_deg,
                pitch_deg=self.pitch_deg,
                roll_deg=0.5,
                chin_nose_ratio=0.95,
                face_center_px=(160.0, 120.0),
            )

        def close(self) -> None:
            return None

    cfg_path = Path(__file__).resolve().parents[2] / "config" / "chiron_thresholds.yaml"
    cfg = load_thresholds_config(cfg_path)
    cfg.quality_gate.max_pitch_deg = 18.0
    cfg.quality_gate.max_yaw_deg = 18.0

    img = np.full((240, 320, 3), 130, dtype=np.uint8)
    t0 = datetime.now(UTC)

    pipe = FaceAlertnessPipeline(cfg, backend=_DroopStub(pitch_deg=22.0))
    for idx in range(5):
        frame = CameraFrame(
            frame_rgb=img,
            width=320,
            height=240,
            timestamp_utc=t0 + timedelta(seconds=idx * 0.2),
            luma_mean=130.0,
        )
        pipe.process_frame(frame)
    summary = pipe.tracker.summary()
    assert pipe.tracker._valid_frames == 5
    assert summary.perclos_pct == 100.0
    assert summary.head_pitch_deg == 22.0

    # Severe lateral yaw (> max_yaw_deg) must still be rejected.
    pipe_yaw = FaceAlertnessPipeline(cfg, backend=_DroopStub(pitch_deg=22.0, yaw_deg=35.0))
    pipe_yaw.process_frame(
        CameraFrame(frame_rgb=img, width=320, height=240, timestamp_utc=t0, luma_mean=130.0)
    )
    assert pipe_yaw.tracker._valid_frames == 0


def test_frontal_human_face_head_pose_passes_quality_gate(thresholds_path: Path) -> None:
    """Level frontal MediaPipe face proportions must read near 0 deg pitch and pass C5."""
    from chiron.camera.quality_gate import evaluate_quality_gate

    cfg = load_thresholds_config(thresholds_path).quality_gate
    pts = np.zeros((468, 3), dtype=np.float64)
    pts[33] = [260.0, 210.0, 0.0]
    pts[263] = [380.0, 210.0, 0.0]
    pts[1] = [320.0, 250.0, 0.0]
    pts[61] = [285.0, 286.0, 0.0]
    pts[291] = [355.0, 286.0, 0.0]
    pts[152] = [320.0, 338.0, 0.0]

    yaw, pitch, roll, _ = compute_head_pose_and_chin_ratio(pts, 640, 480)
    assert abs(yaw) <= 5.0
    assert abs(pitch) <= 10.0
    assert abs(roll) <= 5.0

    frame = CameraFrame(
        frame_rgb=np.full((480, 640, 3), 130, dtype=np.uint8),
        width=640,
        height=480,
        timestamp_utc=utc_now(),
        luma_mean=130.0,
    )
    det = FaceLandmarkResult(
        face_detected=True,
        confidence=0.95,
        landmarks_px=pts,
        yaw_deg=yaw,
        pitch_deg=pitch,
        roll_deg=roll,
        face_center_px=(320.0, 250.0),
    )
    status = evaluate_quality_gate(frame, cfg, detection=det)
    assert status.passed is True
    assert status.guidance_messages == []


def test_head_pose_remains_stable_and_passes_quality_gate_when_opening_mouth(
    thresholds_path: Path,
) -> None:
    """When subject opens mouth or yawns, jaw compensation prevents pitch from exceeding max_pitch_deg."""
    from chiron.camera.quality_gate import evaluate_quality_gate

    cfg = load_thresholds_config(thresholds_path).quality_gate
    # Start with frontal face
    pts = np.zeros((468, 3), dtype=np.float64)
    pts[33] = [260.0, 210.0, 0.0]
    pts[263] = [380.0, 210.0, 0.0]
    pts[1] = [320.0, 250.0, 0.0]
    pts[61] = [285.0, 286.0, 0.0]
    pts[291] = [355.0, 286.0, 0.0]
    pts[152] = [320.0, 338.0, 0.0]
    pts[13] = [320.0, 284.0, 0.0]
    pts[14] = [320.0, 288.0, 0.0]

    # Mouth opens wide: lower lip drops 32px, chin drops 32px
    pts[14, 1] += 32.0
    pts[152, 1] += 32.0
    pts[61, 1] += 6.0
    pts[291, 1] += 6.0

    yaw, pitch, roll, _ = compute_head_pose_and_chin_ratio(pts, 640, 480)
    # Head pitch must remain within normal frontal tolerance (<= 10 deg) despite wide open mouth
    assert abs(yaw) <= 5.0
    assert abs(pitch) <= 10.0
    assert abs(roll) <= 5.0

    frame = CameraFrame(
        frame_rgb=np.full((480, 640, 3), 130, dtype=np.uint8),
        width=640,
        height=480,
        timestamp_utc=utc_now(),
        luma_mean=130.0,
    )
    det = FaceLandmarkResult(
        face_detected=True,
        confidence=0.95,
        landmarks_px=pts,
        yaw_deg=yaw,
        pitch_deg=pitch,
        roll_deg=roll,
        face_center_px=(320.0, 250.0),
    )
    status = evaluate_quality_gate(frame, cfg, detection=det)
    assert status.passed is True
    assert status.guidance_messages == []


def test_opencv_face_backend_fallback_on_incompatible_cpu(monkeypatch: pytest.MonkeyPatch) -> None:
    from chiron.camera.face_metrics import OpenCVFaceBackend, MediaPipeFaceMeshBackend
    import chiron.camera.face_metrics as fm

    # Simulate incompatible CPU (ARMv8 without AES, like Pi 4)
    monkeypatch.setattr(fm, "is_mediapipe_cpu_compatible", lambda: False)

    backend = MediaPipeFaceMeshBackend()
    dummy_frame = np.full((480, 640, 3), 120, dtype=np.uint8)
    res = backend.detect(dummy_frame)

    assert isinstance(res, FaceLandmarkResult)
    assert backend._backend_kind == "opencv"
    assert isinstance(backend._opencv_fallback, OpenCVFaceBackend)
    backend.close()
