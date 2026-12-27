from pathlib import Path

import numpy as np

from chiron.camera.face_metrics import FaceLandmarkResult
from chiron.camera.interfaces import CameraFrame
from chiron.camera.mock_camera import MockCamera
from chiron.camera.quality_gate import evaluate_quality_gate
from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import CameraDefect, utc_now


def test_quality_gate_evaluates_all_mock_defects(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path).quality_gate
    cam = MockCamera()
    cam.open()
    try:
        cam.set_defect(CameraDefect.NONE)
        ok_status = evaluate_quality_gate(cam.read_frame(), cfg)
        assert ok_status.passed is True
        assert ok_status.guidance_messages == []

        cam.set_defect(CameraDefect.DARK)
        dark_status = evaluate_quality_gate(cam.read_frame(), cfg)
        assert dark_status.passed is False
        assert any("lighting" in msg.lower() for msg in dark_status.guidance_messages)

        cam.set_defect(CameraDefect.NO_FACE)
        no_face = evaluate_quality_gate(cam.read_frame(), cfg)
        assert no_face.passed is False
        assert no_face.face_detected is False
        assert len(no_face.guidance_messages) >= 1

        cam.set_defect(CameraDefect.TILTED)
        tilted = evaluate_quality_gate(cam.read_frame(), cfg)
        assert tilted.passed is False
        assert any(
            "upright" in msg.lower() or "straight" in msg.lower()
            for msg in tilted.guidance_messages
        )

        cam.set_defect(CameraDefect.HIGH_MOTION)
        motion = evaluate_quality_gate(cam.read_frame(), cfg)
        assert motion.passed is False
        assert any("still" in msg.lower() for msg in motion.guidance_messages)
    finally:
        cam.close()


def test_quality_gate_uses_landmark_detection_and_frame_motion(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path).quality_gate
    img1 = np.full((240, 320, 3), 135, dtype=np.uint8)
    img2 = np.full((240, 320, 3), 135, dtype=np.uint8)
    ts = utc_now()
    f1 = CameraFrame(frame_rgb=img1, width=320, height=240, timestamp_utc=ts, luma_mean=135.0)
    f2 = CameraFrame(frame_rgb=img2, width=320, height=240, timestamp_utc=ts, luma_mean=135.0)

    good_det = FaceLandmarkResult(
        face_detected=True,
        confidence=0.95,
        landmarks_px=None,
        yaw_deg=3.0,
        pitch_deg=-2.0,
        roll_deg=1.0,
        face_center_px=(160.0, 120.0),
    )
    res_ok = evaluate_quality_gate(f1, cfg, detection=good_det, prev_frame=None)
    assert res_ok.passed is True

    # Low detection confidence -> blocked with guidance
    low_conf = FaceLandmarkResult(
        face_detected=True,
        confidence=0.30,
        landmarks_px=None,
        yaw_deg=2.0,
        pitch_deg=1.0,
        roll_deg=0.0,
    )
    res_low = evaluate_quality_gate(f2, cfg, detection=low_conf, prev_frame=f1)
    assert res_low.passed is False
    assert len(res_low.guidance_messages) >= 1

    # Overexposed glare frame (> max_luma)
    bright_img = np.full((240, 320, 3), 252, dtype=np.uint8)
    bright = CameraFrame(
        frame_rgb=bright_img,
        width=320,
        height=240,
        timestamp_utc=utc_now(),
        luma_mean=252.0,
    )
    res_glare = evaluate_quality_gate(bright, cfg, detection=good_det)
    assert res_glare.passed is False
    assert any(
        "glare" in msg.lower() or "overexposed" in msg.lower()
        for msg in res_glare.guidance_messages
    )


def test_evaluate_live_quality_gate_preserves_cache_on_vision_lock_contention(
    thresholds_path: Path,
) -> None:
    """Preserve prior live gate when wait_for_lock=False hits a busy vision_lock."""
    import threading
    from types import SimpleNamespace

    from chiron.api.screening_runner import evaluate_live_quality_gate
    from chiron.core.schemas import QualityGateStatus

    cfg = load_thresholds_config(thresholds_path)
    cached_gate = QualityGateStatus(
        passed=True,
        face_detected=True,
        luma=135.0,
        yaw_deg=1.0,
        pitch_deg=2.0,
        roll_deg=0.5,
        motion_px=0.5,
        guidance_messages=[],
    )
    lock = threading.Lock()
    state = SimpleNamespace(
        camera=SimpleNamespace(is_mock=False),
        thresholds=cfg,
        vision_warming=False,
        face_backend=None,
        vision_lock=lock,
        latest_gate=cached_gate,
        latest_face=None,
        latest_frame=None,
        latest_ear=None,
        latest_mar=None,
        latest_perclos_pct=None,
        latest_head_pitch_deg=None,
    )
    frame = CameraFrame(
        frame_rgb=np.full((480, 640, 3), 135, dtype=np.uint8),
        width=640,
        height=480,
        timestamp_utc=utc_now(),
        luma_mean=135.0,
    )

    lock.acquire()
    try:
        status = evaluate_live_quality_gate(state, frame, update_cache=True, wait_for_lock=False)
    finally:
        lock.release()

    assert status.face_detected is True
    assert status.passed is True
    assert state.latest_gate is cached_gate


def test_quality_gate_nan_and_inf_resilience(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path).quality_gate
    corrupted_frame = CameraFrame(
        frame_rgb=np.full((240, 320, 3), 135, dtype=np.uint8),
        width=320,
        height=240,
        timestamp_utc=utc_now(),
        luma_mean=float("nan"),
    )
    corrupted_det = FaceLandmarkResult(
        face_detected=True,
        confidence=0.95,
        landmarks_px=None,
        yaw_deg=float("nan"),
        pitch_deg=float("inf"),
        roll_deg=float("-inf"),
    )
    status = evaluate_quality_gate(corrupted_frame, cfg, detection=corrupted_det)
    assert status.passed is False
    assert status.luma == 0.0
    assert status.yaw_deg == 0.0
    assert status.pitch_deg == 0.0
    assert status.roll_deg == 0.0
    assert status.motion_px >= 0.0
