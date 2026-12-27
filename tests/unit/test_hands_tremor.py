from datetime import timedelta
from pathlib import Path

import numpy as np
import pytest

from chiron.camera.hands_tremor import (
    HandLandmarkResult,
    HandsTremorPipeline,
    HandsTremorTracker,
    extract_normalized_hand_point,
    generate_mock_hand_landmarks,
)
from chiron.camera.interfaces import CameraFrame
from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import MockProfile, SignalStatus, utc_now


def _make_hand(dx: float = 0.0, dy: float = 0.0, palm_scale: float = 100.0) -> np.ndarray:
    pts = np.zeros((21, 3), dtype=np.float64)
    # Wrist at (320, 300), middle MCP (9) one palm_scale upward
    pts[0] = [320.0 + dx, 300.0 + dy, 0.0]
    pts[9] = [320.0 + dx, 300.0 - palm_scale + dy, 0.0]
    for tip_idx, offset_x in ((4, -0.4), (8, -0.2), (12, 0.0), (16, 0.2), (20, 0.4)):
        pts[tip_idx] = [
            320.0 + offset_x * palm_scale + dx,
            300.0 - 1.6 * palm_scale + dy,
            0.0,
        ]
    return pts


def test_extract_normalized_hand_point_is_distance_invariant():
    near_hand = _make_hand(dx=10.0, dy=0.0, palm_scale=200.0)
    far_hand = _make_hand(dx=5.0, dy=0.0, palm_scale=100.0)

    near_base = _make_hand(dx=0.0, dy=0.0, palm_scale=200.0)
    far_base = _make_hand(dx=0.0, dy=0.0, palm_scale=100.0)

    delta_near = np.asarray(extract_normalized_hand_point(near_hand)) - np.asarray(
        extract_normalized_hand_point(near_base)
    )
    delta_far = np.asarray(extract_normalized_hand_point(far_hand)) - np.asarray(
        extract_normalized_hand_point(far_base)
    )
    assert delta_near == pytest.approx(delta_far, abs=1e-6)


def test_hands_tremor_tracker_detects_tremor_and_missing_hands():
    fs = 30.0
    t0 = utc_now()
    tracker = HandsTremorTracker(sample_rate_hz=fs, band_hz=(4.0, 12.0))

    # Steady sequence -> very low energy
    for i in range(150):
        lm = _make_hand(dx=0.1 * np.sin(2.0 * np.pi * 1.0 * (i / fs)), palm_scale=100.0)
        tracker.update(
            HandLandmarkResult(hand_detected=True, confidence=0.95, landmarks_px=lm),
            timestamp_utc=t0 + timedelta(seconds=i / fs),
        )
    steady_energy, _, steady_valid = tracker.compute_tremor_energy()
    assert steady_valid is True
    assert steady_energy < 0.08

    # 6.5 Hz tremor sequence -> high band energy (>= 0.20)
    tremor_tracker = HandsTremorTracker(sample_rate_hz=fs, band_hz=(4.0, 12.0))
    for i in range(150):
        amp_px = 6.0  # 6% of 100 px palm length
        lm = _make_hand(dx=amp_px * np.sin(2.0 * np.pi * 6.5 * (i / fs)), palm_scale=100.0)
        tremor_tracker.update(
            HandLandmarkResult(hand_detected=True, confidence=0.95, landmarks_px=lm),
            timestamp_utc=t0 + timedelta(seconds=i / fs),
        )
    tremor_energy, dom_freq, tremor_valid = tremor_tracker.compute_tremor_energy()
    assert tremor_valid is True
    assert tremor_energy >= 0.20
    assert dom_freq == pytest.approx(6.5, abs=0.4)

    # Missing hand in > 50% of frames -> invalid
    drop_tracker = HandsTremorTracker(sample_rate_hz=fs)
    for _i in range(60):
        drop_tracker.update(HandLandmarkResult(hand_detected=False), timestamp_utc=t0)
    _, _, drop_valid = drop_tracker.compute_tremor_energy()
    assert drop_valid is False


class _SequenceHandBackend:
    def __init__(self, landmarks_seq: list[np.ndarray]) -> None:
        self._seq = landmarks_seq
        self._idx = 0
        self.closed = False

    def detect(self, frame_rgb: np.ndarray) -> HandLandmarkResult:
        lm = self._seq[self._idx % len(self._seq)]
        self._idx += 1
        return HandLandmarkResult(hand_detected=True, confidence=0.94, landmarks_px=lm)

    def close(self) -> None:
        self.closed = True


def test_hands_tremor_pipeline_cross_checks_gyro_and_camera(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    fps = 30.0
    duration_sec = 4.0
    n_cam = int(fps * duration_sec)
    n_gyro = int(100.0 * duration_sec)

    # Agreeing FIT case
    cam_seq_fit = [
        generate_mock_hand_landmarks(MockProfile.FIT, t_sec=i / fps) for i in range(n_cam)
    ]
    gyro_t = np.arange(n_gyro) / 100.0
    gyro_fit = np.column_stack(
        [0.4 * np.sin(2.0 * np.pi * 1.2 * gyro_t), np.zeros(n_gyro), np.zeros(n_gyro)]
    )
    frames = [
        CameraFrame(
            frame_rgb=np.zeros((240, 320, 3), dtype=np.uint8),
            width=320,
            height=240,
            timestamp_utc=utc_now(),
            luma_mean=128.0,
        )
        for _ in range(n_cam)
    ]

    fit_backend = _SequenceHandBackend(cam_seq_fit)
    pipeline = HandsTremorPipeline(cfg, backend=fit_backend)
    res_fit = pipeline.analyze_frames(frames, gyro_fit, gyro_sample_rate_hz=100.0, camera_fps=fps)
    assert res_fit.status == SignalStatus.OK
    assert res_fit.retest_required is False

    # Disagreement case: strong 6.5 Hz tremor on gyro vs calm camera landmarks -> UNCERTAIN
    gyro_tremor = np.column_stack(
        [10.0 * np.sin(2.0 * np.pi * 6.5 * gyro_t), np.zeros(n_gyro), np.zeros(n_gyro)]
    )
    res_disagree = pipeline.analyze_frames(
        frames, gyro_tremor, gyro_sample_rate_hz=100.0, camera_fps=fps
    )
    assert res_disagree.status == SignalStatus.UNCERTAIN
    assert res_disagree.retest_required is True
    pipeline.close()
    assert fit_backend.closed is True


def test_hand_connections_topology_and_backend_confidence():
    from chiron.camera.hands_tremor import HAND_CONNECTIONS, MediaPipeHandsBackend

    # Hand connections should cover 21 landmarks properly
    assert len(HAND_CONNECTIONS) >= 15
    for idx1, idx2 in HAND_CONNECTIONS:
        assert 0 <= idx1 < 21
        assert 0 <= idx2 < 21

    backend = MediaPipeHandsBackend()
    assert backend._min_conf == pytest.approx(0.40)
