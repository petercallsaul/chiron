"""Asynchronous <= 90 s pre-op screening stage orchestrator for Chiron sidecar."""

from __future__ import annotations

import asyncio
import logging
import math
import threading
from typing import TYPE_CHECKING

import numpy as np

from chiron.camera.face_metrics import (
    LEFT_EYE_IDX,
    MOUTH_OUTER_IDX,
    RIGHT_EYE_IDX,
    FaceAlertnessPipeline,
    FaceLandmarkResult,
    MediaPipeFaceMeshBackend,
    compute_eye_aspect_ratio,
    compute_mouth_aspect_ratio,
)
from chiron.camera.hands_tremor import (
    HandLandmarkResult,
    HandsTremorPipeline,
    MediaPipeHandsBackend,
)
from chiron.camera.interfaces import CameraFrame
from chiron.camera.quality_gate import evaluate_quality_gate
from chiron.camera.rppg import (
    compute_chrom_rppg_signal,
    compute_pos_rppg_signal,
    estimate_hr_from_rppg_signal,
)
from chiron.core.schemas import (
    AssessmentSession,
    AssessmentStage,
    EyeAlertnessFeatures,
    MockProfile,
    QualityGateStatus,
    SensorType,
    SignalStatus,
    VitalsReading,
)
from chiron.fusion.fusion_engine import (
    evaluate_fatigue_verdict,
    evaluate_stress_verdict,
    evaluate_tremor_verdict,
    evaluate_vitals_verdict,
    fuse_screening_signals,
)
from chiron.fusion.response_policy import apply_response_policy

if TYPE_CHECKING:
    from chiron.api.server import _EngineState

LOGGER = logging.getLogger(__name__)

_ORIG_FACE_PIPELINE = FaceAlertnessPipeline
_ORIG_HANDS_PIPELINE = HandsTremorPipeline


def mock_eye_features_for_profile(profile: MockProfile) -> EyeAlertnessFeatures:
    """Provide deterministic geometric C1-C3 eye/head metrics matching mock profiles."""
    if profile == MockProfile.CAUTION_FATIGUE:
        return EyeAlertnessFeatures(
            ear=0.23,
            blink_rate_bpm=21.0,
            perclos_pct=19.5,
            mar=0.045,
            yawn_count=2,
            head_pitch_deg=12.0,
            chin_nose_ratio=0.84,
        )
    return EyeAlertnessFeatures(
        ear=0.32,
        blink_rate_bpm=14.0,
        perclos_pct=3.5,
        mar=0.018,
        yawn_count=0,
        head_pitch_deg=1.5,
        chin_nose_ratio=0.98,
    )


def _update_latest_face_telemetry(
    state: _EngineState,
    frame: CameraFrame,
    detection: FaceLandmarkResult | None,
    qg: QualityGateStatus,
) -> None:
    """Update shared CV preview telemetry safely after evaluating a frame."""
    state.latest_frame = frame
    state.latest_gate = qg
    if state.camera.is_mock:
        mock_eye = mock_eye_features_for_profile(state.sensors.get_profile())
        state.latest_face = None
        state.latest_hand = None
        if qg.face_detected:
            state.latest_ear = mock_eye.ear
            state.latest_mar = mock_eye.mar
            state.latest_perclos_pct = mock_eye.perclos_pct
            state.latest_head_pitch_deg = qg.pitch_deg
        else:
            state.latest_ear = None
            state.latest_mar = None
            state.latest_perclos_pct = None
            state.latest_head_pitch_deg = None
        state.latest_hand_detected = bool(
            qg.face_detected
            and state.active_session
            and state.active_session.stage == AssessmentStage.TREMOR
        )
        return

    state.latest_face = detection
    if (
        detection is not None
        and detection.face_detected
        and detection.landmarks_px is not None
        and len(detection.landmarks_px) >= 403
    ):
        pts = np.asarray(detection.landmarks_px, dtype=np.float64)
        left_ear = compute_eye_aspect_ratio(pts[list(LEFT_EYE_IDX), :2])
        right_ear = compute_eye_aspect_ratio(pts[list(RIGHT_EYE_IDX), :2])
        ear_val = 0.5 * (left_ear + right_ear)
        mar_val = compute_mouth_aspect_ratio(pts[list(MOUTH_OUTER_IDX), :2])
        pitch_val = float(detection.pitch_deg)

        state.latest_ear = round(ear_val, 4) if math.isfinite(ear_val) else None
        state.latest_mar = round(mar_val, 4) if math.isfinite(mar_val) else None
        state.latest_head_pitch_deg = round(pitch_val, 2) if math.isfinite(pitch_val) else None
    else:
        state.latest_ear = None
        state.latest_mar = None
        state.latest_head_pitch_deg = None


def read_camera_frame_locked(state: _EngineState) -> CameraFrame:
    """Acquire one frame under camera_lock and track hardware error state."""
    with state.camera_lock:
        try:
            frame = state.camera.read_frame()
            if state.camera.is_mock:
                frame.metadata["mock_profile"] = state.sensors.get_profile().value
            state.camera_ready = True
            state.camera_error = None
            return frame
        except Exception as exc:  # noqa: BLE001
            if not state.camera.health_check():
                state.camera_ready = False
                state.camera_error = str(exc)
            raise


_VISION_CONTENDED = object()


def _detect_face_for_gate(
    state: _EngineState,
    frame: CameraFrame,
    *,
    wait_for_lock: bool = True,
) -> FaceLandmarkResult | None | object:
    """Run FaceMeshBackend detection on non-mock camera frames lacking face metadata."""
    if state.camera.is_mock or "defect" in frame.metadata or "face_detected" in frame.metadata:
        return None
    if not wait_for_lock and getattr(state, "vision_warming", False) and state.face_backend is None:
        return _VISION_CONTENDED
    acquired = state.vision_lock.acquire(blocking=wait_for_lock)
    if not acquired:
        return _VISION_CONTENDED
    try:
        if state.face_backend is None:
            state.face_backend = MediaPipeFaceMeshBackend(
                min_detection_confidence=state.thresholds.quality_gate.min_face_confidence
            )
        try:
            return state.face_backend.detect(frame.frame_rgb)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Face detection unavailable for C5 quality gate: %s", exc)
            return None
    finally:
        state.vision_lock.release()


def evaluate_live_quality_gate(
    state: _EngineState,
    frame: CameraFrame,
    *,
    prev_frame: CameraFrame | None = None,
    prev_center_px: tuple[float, float] | None = None,
    update_cache: bool = True,
    wait_for_lock: bool = True,
) -> QualityGateStatus:
    """Evaluate C5 Quality Gate across both mock metadata and real camera streams."""
    detection = _detect_face_for_gate(state, frame, wait_for_lock=wait_for_lock)
    if detection is _VISION_CONTENDED:
        if state.latest_gate is not None:
            return state.latest_gate
        detection = None
    qg = evaluate_quality_gate(
        frame,
        state.thresholds.quality_gate,
        detection=detection,  # type: ignore[arg-type]
        prev_frame=prev_frame,
        prev_center_px=prev_center_px,
    )
    if update_cache:
        _update_latest_face_telemetry(state, frame, detection, qg)  # type: ignore[arg-type]
    return qg


async def _wait_for_quality_gate(
    state: _EngineState,
    session: AssessmentSession,
    *,
    poll_interval_sec: float,
) -> None:
    """Block and retry C5 quality gate until face/lighting/pose/motion pass."""
    prev_frame: CameraFrame | None = None
    prev_center_px: tuple[float, float] | None = None
    gate_elapsed = 0.0
    while True:
        frame = await asyncio.to_thread(read_camera_frame_locked, state)
        detection = await asyncio.to_thread(_detect_face_for_gate, state, frame)
        if detection is _VISION_CONTENDED:
            if state.latest_gate is not None:
                qg = state.latest_gate
            else:
                detection = None
        if detection is not _VISION_CONTENDED:
            qg = evaluate_quality_gate(
                frame,
                state.thresholds.quality_gate,
                detection=detection,  # type: ignore[arg-type]
                prev_frame=prev_frame,
                prev_center_px=prev_center_px,
            )
            _update_latest_face_telemetry(state, frame, detection, qg)  # type: ignore[arg-type]
            prev_frame = frame
            prev_center_px = (
                detection.face_center_px
                if isinstance(detection, FaceLandmarkResult)
                else None
            )
        session.quality_gate = qg
        if session.stage == AssessmentStage.QUALITY_GATE:
            session.stage_elapsed_sec = round(gate_elapsed, 2)
        if qg.passed:
            return
        await asyncio.sleep(poll_interval_sec)
        gate_elapsed += poll_interval_sec
        session.elapsed_sec = round(session.elapsed_sec + poll_interval_sec, 3)


def _extract_rppg_hr_from_frames(
    frames: list[CameraFrame],
    *,
    method: str,
    fallback_duration_sec: float,
) -> float | None:
    """Extract contactless rPPG heart rate from RGB CameraFrames using timestamp FPS."""
    valid_frames = [f for f in frames if f.frame_rgb is not None and f.frame_rgb.size > 0]
    if len(valid_frames) < 16:
        return None
    elapsed_ts = (valid_frames[-1].timestamp_utc - valid_frames[0].timestamp_utc).total_seconds()
    if elapsed_ts > 0.2:
        cam_fps = float(len(valid_frames) - 1) / elapsed_ts
    else:
        cam_fps = float(len(valid_frames)) / max(0.1, fallback_duration_sec)
    rgb_frames = [f.frame_rgb for f in valid_frames]
    method_upper = method.strip().upper()
    if method_upper == "CHROM":
        bvp_sig = compute_chrom_rppg_signal(rgb_frames, fps=cam_fps)
    else:
        bvp_sig = compute_pos_rppg_signal(rgb_frames, fps=cam_fps)
    rppg_res = estimate_hr_from_rppg_signal(bvp_sig, fps=cam_fps, method=method_upper)
    return rppg_res.estimated_hr_bpm if rppg_res.quality_ok else None


_MIN_BASELINE_COVERAGE = 0.25


def _mean_vitals(samples: list[VitalsReading]) -> VitalsReading:
    """Average each vital over the samples that measured it; too few leaves it None."""
    if not samples:
        raise ValueError("Cannot average empty vitals sample list")
    needed = max(1, math.ceil(_MIN_BASELINE_COVERAGE * len(samples)))

    def _mean(field: str, digits: int) -> float | None:
        vals = [v for v in (getattr(s, field) for s in samples) if v is not None]
        return round(sum(vals) / len(vals), digits) if len(vals) >= needed else None

    return VitalsReading(
        hr_bpm=_mean("hr_bpm", 2),
        spo2_pct=_mean("spo2_pct", 2),
        skin_temp_c=_mean("skin_temp_c", 2),
        ecg_mv=_mean("ecg_mv", 3),
        ecg_hrv_ms=_mean("ecg_hrv_ms", 2),
    )


def _simulated_stress_waveforms(
    vitals: VitalsReading, *, ecg_fs_hz: float
) -> dict[str, tuple[np.ndarray, float]]:
    """Synthesize pulse and ECG traces for the mock simulator only, never for real hardware."""
    hr_bpm = float(vitals.hr_bpm or 0.0)
    hrv_ms = float(vitals.ecg_hrv_ms or 0.0)
    t_bvp = np.arange(0.0, 10.0, 1.0 / 100.0)
    hrv_mod_rad = 0.25 if hrv_ms > 42.0 else 0.08
    bvp = np.sin(
        2.0 * np.pi * max(0.6, hr_bpm / 60.0) * t_bvp
        + hrv_mod_rad * np.sin(2.0 * np.pi * 0.25 * t_bvp)
    )
    n_ecg = max(125, int(round(10.0 * ecg_fs_hz)))
    ecg = np.zeros(n_ecg, dtype=np.float64)
    rr_base_sec = 60.0 / max(40.0, hr_bpm)
    rr_jitter_sec = max(0.002, min(0.09, hrv_ms / 2000.0))
    half_w = max(2, int(round(0.025 * ecg_fs_hz)))
    t_beat, beat_idx = 0.25, 0
    while t_beat < 9.85:
        center = int(round(t_beat * ecg_fs_hz))
        for k in range(max(0, center - half_w), min(n_ecg, center + half_w + 1)):
            ecg[k] += float(np.exp(-0.5 * (((k / ecg_fs_hz) - t_beat) / 0.008) ** 2))
        beat_idx += 1
        t_beat += max(0.32, rr_base_sec + rr_jitter_sec * (1.0 if beat_idx % 2 == 0 else -1.0))
    return {"bvp": (bvp, 100.0), "ecg": (ecg, ecg_fs_hz)}


def _look_up_surgeon_specialty(state: _EngineState, surgeon_id: str) -> str | None:
    for profile in state.cloud.list_surgeons():
        if profile.surgeon_id == surgeon_id:
            return profile.specialty
    for entry in state.cloud.list_roster():
        if entry.surgeon_id == surgeon_id:
            return entry.specialty
    return None


class _LockingFaceBackend:
    """Adapter sharing a persistent face backend under ``vision_lock`` without closing it."""

    def __init__(self, backend: MediaPipeFaceMeshBackend, lock: threading.Lock) -> None:
        self._backend = backend
        self._lock = lock
        self.last_result: FaceLandmarkResult | None = None

    def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
        with self._lock:
            res = self._backend.detect(frame_rgb)
        self.last_result = res
        return res

    def close(self) -> None:
        return None


class _PrecomputedHandBackend:
    """Replay incremental hand landmark detections collected live during TREMOR."""

    def __init__(self, results: list[HandLandmarkResult]) -> None:
        self._results = iter(results)

    def detect(self, _frame_rgb: np.ndarray) -> HandLandmarkResult:
        return next(self._results, HandLandmarkResult(hand_detected=False, confidence=0.0))

    def close(self) -> None:
        return None


def _ensure_hand_backend(state: _EngineState) -> object:
    with state.vision_lock:
        if state.hand_backend is None:
            if HandsTremorPipeline is not _ORIG_HANDS_PIPELINE:
                pipe = HandsTremorPipeline(state.thresholds)
                state.hand_backend = getattr(pipe, "_backend", None) or MediaPipeHandsBackend()
            else:
                state.hand_backend = MediaPipeHandsBackend()
        return state.hand_backend


def _detect_hand_locked(state: _EngineState, frame: CameraFrame) -> HandLandmarkResult | None:
    if state.camera.is_mock or frame.frame_rgb is None or frame.frame_rgb.size == 0:
        return None
    try:
        backend = _ensure_hand_backend(state)
        with state.vision_lock:
            return backend.detect(frame.frame_rgb)  # type: ignore[attr-defined]
    except Exception as exc:  # noqa: BLE001
        LOGGER.debug("Live hand detection failed: %s", exc)
        return None


def warmup_vision_backends(state: _EngineState) -> None:
    """Pre-initialize TFLite MediaPipe Face + Hand landmarker graphs off the event loop."""
    if state.camera.is_mock or not state.camera_ready:
        state.vision_warming = False
        return
    from chiron.camera.face_metrics import is_mediapipe_cpu_compatible

    if not is_mediapipe_cpu_compatible():
        LOGGER.info("MediaPipe C++ binary incompatible with host CPU; activating high-performance OpenCV face backend.")
    dummy = np.zeros((64, 64, 3), dtype=np.uint8)
    try:
        state.vision_warming = True
        if state.face_backend is None:
            local_face = MediaPipeFaceMeshBackend(
                min_detection_confidence=state.thresholds.quality_gate.min_face_confidence
            )
            local_face.detect(dummy)
            with state.vision_lock:
                if state.face_backend is None:
                    state.face_backend = local_face
                    local_face = None
            if local_face is not None:
                local_face.close()
        if state.hand_backend is None:
            local_hand = MediaPipeHandsBackend()
            local_hand.detect(dummy)
            with state.vision_lock:
                if state.hand_backend is None:
                    state.hand_backend = local_hand
                    local_hand = None
            if local_hand is not None:
                local_hand.close()
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("Vision warmup skipped: %s", exc)
    finally:
        state.vision_warming = False


def _read_vitals_locked(state: _EngineState) -> VitalsReading:
    lock = getattr(state, "sensor_lock", None)
    if lock is not None:
        with lock:
            return state.sensors.read_vitals()
    return state.sensors.read_vitals()


def _read_stress_waveforms_locked(
    state: _EngineState,
) -> dict[str, tuple[np.ndarray, float]] | None:
    with state.sensor_lock:
        return state.sensors.read_stress_waveforms()


def _read_driver_sample_locked(state: _EngineState, driver: object) -> object:
    lock = getattr(state, "sensor_lock", None)
    if lock is not None:
        with lock:
            return driver.read_sample()  # type: ignore[attr-defined]
    return driver.read_sample()  # type: ignore[attr-defined]


def _read_imu_window_locked(
    state: _EngineState,
    *,
    duration_sec: float,
    sample_rate_hz: float,
) -> np.ndarray:
    try:
        # Not under sensor_lock: this runs for 20 s and would freeze live telemetry. Each sample
        # is a single atomic I2C transaction on the driver's own bus handle.
        return state.sensors.read_imu_window(
            duration_sec=duration_sec,
            sample_rate_hz=sample_rate_hz,
        )
    except Exception as exc:  # noqa: BLE001
        LOGGER.warning("IMU window acquisition failed: %s", exc)
        return np.empty((0, 3), dtype=np.float64)


async def run_screening_session(
    state: _EngineState,
    session: AssessmentSession,
    *,
    time_scale: float = 1.0,
) -> None:
    """Execute QUALITY_GATE -> BASELINE -> TREMOR -> ALERTNESS -> RESULT inside <= 90 s."""
    cfg = state.thresholds
    scale = float(max(0.001, min(2.0, time_scale)))
    poll_sec = max(0.02, min(0.25, 0.25 * scale))

    try:
        # 1. C5 Quality Gate
        session.stage = AssessmentStage.QUALITY_GATE
        session.stage_duration_sec = 0.0
        session.stage_elapsed_sec = 0.0
        await _wait_for_quality_gate(state, session, poll_interval_sec=poll_sec)

        # 2. Baseline vitals & AD8232 ECG (30 s nominal)
        baseline_nominal = float(cfg.assessment.baseline_sec)
        baseline_total = baseline_nominal * scale
        session.stage = AssessmentStage.BASELINE
        session.stage_duration_sec = round(baseline_nominal, 2)
        session.stage_elapsed_sec = 0.0
        baseline_samples: list[VitalsReading] = []
        baseline_acc_samples: list[list[float]] = []
        imu_driver = state.sensors.drivers.get(SensorType.MPU6050)
        n_baseline_steps = max(3, int(round(baseline_total / max(0.02, min(0.5, 0.5 * scale)))))
        step_dt = baseline_total / float(n_baseline_steps)
        loop = asyncio.get_running_loop()
        base_start = loop.time()
        elapsed_before_base = session.elapsed_sec
        prev_preview_frame: CameraFrame | None = None
        prev_preview_center: tuple[float, float] | None = None

        for step in range(n_baseline_steps):
            vital_sample = None
            for attempt in range(3):
                try:
                    vital_sample = await asyncio.to_thread(_read_vitals_locked, state)
                    break
                except Exception as exc:  # noqa: BLE001
                    if attempt < 2:
                        await asyncio.sleep(0.05)
                        continue
                    LOGGER.warning("Vitals read failed after retries: %s", exc)
                    vital_sample = VitalsReading()  # nothing measured on this step
            if vital_sample is not None:
                baseline_samples.append(vital_sample)
            if imu_driver is not None and imu_driver.health_check():
                try:
                    imu_sample = await asyncio.to_thread(
                        _read_driver_sample_locked, state, imu_driver
                    )
                    imu_vals = getattr(imu_sample, "values", {})
                    baseline_acc_samples.append(
                        [
                            float(imu_vals.get("ax_g", 0.0)),
                            float(imu_vals.get("ay_g", 0.0)),
                            float(imu_vals.get("az_g", 1.0)),
                        ]
                    )
                except Exception as exc:  # noqa: BLE001
                    LOGGER.debug("IMU sample read failed during baseline: %s", exc)
            if not state.camera.is_mock and step % 4 == 0:
                try:
                    preview_frame = await asyncio.to_thread(read_camera_frame_locked, state)
                    det = await asyncio.to_thread(_detect_face_for_gate, state, preview_frame)
                    if det is _VISION_CONTENDED:
                        det = None
                    qg = evaluate_quality_gate(
                        preview_frame,
                        cfg.quality_gate,
                        detection=det,  # type: ignore[arg-type]
                        prev_frame=prev_preview_frame,
                        prev_center_px=prev_preview_center,
                    )
                    prev_preview_frame = preview_frame
                    prev_preview_center = (
                        det.face_center_px if isinstance(det, FaceLandmarkResult) else None
                    )
                    _update_latest_face_telemetry(state, preview_frame, det, qg)  # type: ignore[arg-type]
                except Exception:
                    pass
            target_t = base_start + float(step + 1) * step_dt
            await asyncio.sleep(max(0.0, target_t - loop.time()))
            stage_nom = min(baseline_nominal, round(float(step + 1) * (step_dt / scale), 2))
            session.stage_elapsed_sec = stage_nom
            session.elapsed_sec = round(elapsed_before_base + stage_nom, 2)
        avg_vitals = _mean_vitals(baseline_samples)

        is_mock_sensors = bool(state.sensors.drivers) and all(
            d.is_mock for d in state.sensors.drivers.values()
        )
        temp_arr = np.array(
            [s.skin_temp_c for s in baseline_samples if s.skin_temp_c is not None],
            dtype=np.float64,
        )
        waveforms = (
            _simulated_stress_waveforms(
                avg_vitals, ecg_fs_hz=float(cfg.assessment.sampling_rates_hz.ecg)
            )
            if is_mock_sensors
            else await asyncio.to_thread(_read_stress_waveforms_locked, state)
        )

        if is_mock_sensors:
            seed_val = int(
                round(
                    float(avg_vitals.hr_bpm or 70.0) * 10.0
                    + float(avg_vitals.ecg_hrv_ms or 0.0)
                )
            )
            rng = np.random.default_rng(max(0, seed_val))
            acc_g = np.tile([0.0, 0.0, 1.0], (100, 1)) + rng.normal(
                0.0, 0.012, size=(100, 3)
            )
            acc_fs_hz = float(cfg.assessment.sampling_rates_hz.mpu6050)
        elif len(baseline_acc_samples) >= 2:
            acc_g = np.asarray(baseline_acc_samples, dtype=np.float64)
            acc_fs_hz = max(
                1.0, len(baseline_acc_samples) / max(1.0, float(cfg.assessment.baseline_sec))
            )
        else:
            acc_g = np.empty((0, 3), dtype=np.float64)
            acc_fs_hz = 1.0
        # The stress model needs a real pulse wave, ECG, skin temperature and motion. If any is
        # absent the verdict is MISSING; scoring substitutes would invent a stress level.
        stress_pred = None
        if waveforms is not None and avg_vitals.skin_temp_c is not None and len(acc_g):
            stress_pred = state.stress_clf.predict_from_windows(
                bvp_or_ir=waveforms["bvp"][0],
                bvp_fs_hz=waveforms["bvp"][1],
                ecg_mv=waveforms["ecg"][0],
                ecg_fs_hz=waveforms["ecg"][1],
                temp_c=temp_arr,
                temp_fs_hz=max(1.0, len(temp_arr) / max(1.0, float(cfg.assessment.baseline_sec))),
                acc_g=acc_g,
                acc_fs_hz=acc_fs_hz,
                thresholds=cfg.stress,
            )

        # 3. Hand steadiness test (20 s gyro FFT & C4 camera cross-check)
        tremor_nominal = float(cfg.assessment.tremor_sec)
        tremor_total = tremor_nominal * scale
        session.stage = AssessmentStage.TREMOR
        session.stage_duration_sec = round(tremor_nominal, 2)
        session.stage_elapsed_sec = 0.0
        state.latest_face = None
        state.latest_gate = None
        n_tremor_frames = 30
        tremor_dt = tremor_total / float(n_tremor_frames)
        live_tremor_dt = 1.0 / 25.0
        imu_window_sec = max(2.0, min(float(cfg.assessment.tremor_sec), tremor_total * 20.0))

        async def _capture_tremor_frames() -> tuple[list[CameraFrame], list[HandLandmarkResult]]:
            frames_out: list[CameraFrame] = []
            hand_out: list[HandLandmarkResult] = []
            inner_loop = asyncio.get_running_loop()
            start_t = inner_loop.time()
            deadline = start_t + tremor_total
            elapsed_before = session.elapsed_sec

            if state.camera.is_mock:
                for idx in range(n_tremor_frames):
                    frame = await asyncio.to_thread(read_camera_frame_locked, state)
                    state.latest_frame = frame
                    frames_out.append(frame)
                    remaining = (start_t + float(idx + 1) * tremor_dt) - inner_loop.time()
                    await asyncio.sleep(max(0.0, remaining))
                    stage_nom = min(tremor_nominal, round(float(idx + 1) * (tremor_dt / scale), 2))
                    session.stage_elapsed_sec = stage_nom
                    session.elapsed_sec = round(elapsed_before + stage_nom, 2)
                return frames_out, hand_out

            await asyncio.to_thread(_ensure_hand_backend, state)
            idx = 0
            while inner_loop.time() < deadline or idx < 8:
                frame = await asyncio.to_thread(read_camera_frame_locked, state)
                hand_res = await asyncio.to_thread(_detect_hand_locked, state, frame)
                if hand_res is None:
                    hand_res = HandLandmarkResult(hand_detected=False, confidence=0.0)
                state.latest_frame = frame
                state.latest_hand = hand_res
                state.latest_hand_detected = bool(hand_res.hand_detected)
                frames_out.append(frame)
                hand_out.append(hand_res)
                idx += 1
                now = inner_loop.time()
                stage_nom = min(tremor_nominal, round((now - start_t) / scale, 2))
                session.stage_elapsed_sec = stage_nom
                session.elapsed_sec = round(elapsed_before + stage_nom, 2)
                if idx >= 8 and now >= deadline:
                    break
                next_t = start_t + float(idx) * live_tremor_dt
                sleep_dur = min(max(0.0, next_t - now), max(0.0, deadline - now))
                if sleep_dur > 0.0:
                    await asyncio.sleep(sleep_dur)
            session.stage_elapsed_sec = round(tremor_nominal, 2)
            session.elapsed_sec = round(elapsed_before + tremor_nominal, 2)
            return frames_out, hand_out

        (tremor_frames, tremor_hands), gyro_xyz = await asyncio.gather(
            _capture_tremor_frames(),
            asyncio.to_thread(
                _read_imu_window_locked,
                state,
                duration_sec=imu_window_sec,
                sample_rate_hz=cfg.assessment.sampling_rates_hz.mpu6050,
            ),
        )
        state.latest_hand = None
        state.latest_hand_detected = False

        if state.camera.is_mock:
            tremor_cam_fps = 15.0
        else:
            ts_span = (
                tremor_frames[-1].timestamp_utc - tremor_frames[0].timestamp_utc
            ).total_seconds()
            tremor_cam_fps = (
                float(len(tremor_frames) - 1) / ts_span
                if ts_span > 0.05
                else float(len(tremor_frames)) / max(0.1, tremor_total)
            )

        def _run_hands_analysis() -> object:
            if HandsTremorPipeline is _ORIG_HANDS_PIPELINE:
                backend = (
                    _PrecomputedHandBackend(tremor_hands)
                    if (not state.camera.is_mock and tremor_hands)
                    else None
                )
                hands_pipe = HandsTremorPipeline(cfg, backend=backend)  # type: ignore[arg-type]
            else:
                hands_pipe = HandsTremorPipeline(cfg)
            try:
                return hands_pipe.analyze_frames(
                    tremor_frames,
                    gyro_xyz,
                    gyro_sample_rate_hz=cfg.assessment.sampling_rates_hz.mpu6050,
                    camera_fps=tremor_cam_fps,
                )
            finally:
                hands_pipe.close()

        tremor_res = await asyncio.to_thread(_run_hands_analysis)  # type: ignore[assignment]

        # 4. Facial alertness check (C5 check + 30 s C1-C3 eye/yawn/pose)
        await _wait_for_quality_gate(state, session, poll_interval_sec=poll_sec)
        state.latest_hand_detected = False
        alert_nominal = float(cfg.assessment.alertness_sec)
        alert_total = alert_nominal * scale
        session.stage = AssessmentStage.ALERTNESS
        session.stage_duration_sec = round(alert_nominal, 2)
        session.stage_elapsed_sec = 0.0
        alert_frames: list[CameraFrame] = []
        loop = asyncio.get_running_loop()
        alert_start = loop.time()
        alert_deadline = alert_start + alert_total
        elapsed_before_alert = session.elapsed_sec

        if state.camera.is_mock:
            n_alert_steps = 15
            alert_dt = alert_total / float(n_alert_steps)
            for idx in range(n_alert_steps):
                frame = await asyncio.to_thread(read_camera_frame_locked, state)
                state.latest_frame = frame
                alert_frames.append(frame)
                remaining = (alert_start + float(idx + 1) * alert_dt) - loop.time()
                await asyncio.sleep(max(0.0, remaining))
                stage_nom = min(alert_nominal, round(float(idx + 1) * (alert_dt / scale), 2))
                session.stage_elapsed_sec = stage_nom
                session.elapsed_sec = round(elapsed_before_alert + stage_nom, 2)
            eye_features = mock_eye_features_for_profile(state.sensors.get_profile())
        else:
            face_pipe: FaceAlertnessPipeline | None = None
            try:
                if FaceAlertnessPipeline is _ORIG_FACE_PIPELINE:
                    with state.vision_lock:
                        if state.face_backend is None:
                            state.face_backend = MediaPipeFaceMeshBackend()
                        shared_face = state.face_backend
                    locking_face: _LockingFaceBackend | None = _LockingFaceBackend(
                        shared_face, state.vision_lock
                    )
                    face_pipe = FaceAlertnessPipeline(cfg, backend=locking_face)  # type: ignore[arg-type]
                else:
                    locking_face = None
                    face_pipe = FaceAlertnessPipeline(cfg)
                target_fps = 20.0 if cfg.rppg.enabled else 12.0
                alert_dt = 1.0 / target_fps
                min_alert_frames = 60 if cfg.rppg.enabled else 8
                idx = 0
                while loop.time() < alert_deadline or idx < min_alert_frames:
                    frame = await asyncio.to_thread(read_camera_frame_locked, state)
                    qg, live_feat = await asyncio.to_thread(face_pipe.process_frame, frame)
                    det = locking_face.last_result if locking_face is not None else None
                    state.latest_frame = frame
                    state.latest_gate = qg
                    if det is not None:
                        state.latest_face = det
                    if live_feat is not None:
                        state.latest_ear = live_feat.ear
                        state.latest_mar = live_feat.mar
                        state.latest_perclos_pct = live_feat.perclos_pct
                        state.latest_head_pitch_deg = live_feat.head_pitch_deg
                    elif det is not None:
                        _update_latest_face_telemetry(state, frame, det, qg)
                    if len(alert_frames) < 240:
                        alert_frames.append(frame)
                    idx += 1
                    now = loop.time()
                    stage_nom = min(alert_nominal, round((now - alert_start) / scale, 2))
                    session.stage_elapsed_sec = stage_nom
                    session.elapsed_sec = round(elapsed_before_alert + stage_nom, 2)
                    if idx >= min_alert_frames and now >= alert_deadline:
                        break
                    next_t = alert_start + float(idx) * alert_dt
                    sleep_dur = min(max(0.0, next_t - now), max(0.0, alert_deadline - now))
                    if sleep_dur > 0.0 and now < alert_deadline:
                        await asyncio.sleep(sleep_dur)
                session.stage_elapsed_sec = round(alert_nominal, 2)
                session.elapsed_sec = round(elapsed_before_alert + alert_nominal, 2)
                eye_features = face_pipe.tracker.summary()
            finally:
                if face_pipe is not None and FaceAlertnessPipeline is not _ORIG_FACE_PIPELINE:
                    face_pipe.close()

        state.latest_ear = eye_features.ear
        state.latest_mar = eye_features.mar
        state.latest_perclos_pct = eye_features.perclos_pct
        state.latest_head_pitch_deg = eye_features.head_pitch_deg
        # All-zero features mean no face was ever tracked, which is not evidence of alertness.
        face_tracked = eye_features.ear > 0.0 or eye_features.chin_nose_ratio > 0.0
        fatigue_pred = (
            state.fatigue_clf.predict(eye_features, cfg.eye_alertness) if face_tracked else None
        )

        # 5. Optional C6 Contactless rPPG cross-check
        rppg_hr_bpm: float | None = None
        if cfg.rppg.enabled:
            try:
                if state.camera.is_mock:
                    if state.sensors.get_profile() == MockProfile.UNCERTAIN:
                        rppg_hr_bpm = (avg_vitals.hr_bpm or 0.0) + cfg.rppg.cross_check_margin_bpm + 6.0
                    else:
                        rppg_hr_bpm = (avg_vitals.hr_bpm or 0.0) + 1.5
                else:
                    rppg_hr_bpm = await asyncio.to_thread(
                        _extract_rppg_hr_from_frames,
                        alert_frames,
                        method=cfg.rppg.method,
                        fallback_duration_sec=alert_total,
                    )
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("Optional rPPG calculation error: %s", exc)
        state.latest_rppg_hr_bpm = round(rppg_hr_bpm, 2) if rppg_hr_bpm is not None else None

        # 6. Simulated quality flags. On hardware, signal quality is already judged over the whole
        # baseline: unmeasured vitals are None and scored as missing or uncertain.
        degraded_sensors = []
        for stype, driver in state.sensors.drivers.items() if is_mock_sensors else ():
            try:
                sample = await asyncio.to_thread(_read_driver_sample_locked, state, driver)
                if not getattr(sample, "quality_ok", True):
                    degraded_sensors.append(stype.value)
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("Sensor %s read failed during health check: %s", stype.value, exc)
                degraded_sensors.append(stype.value)
        vitals_verdict = evaluate_vitals_verdict(avg_vitals, cfg, rppg_hr_bpm=rppg_hr_bpm)
        if degraded_sensors and vitals_verdict.status in (SignalStatus.OK, SignalStatus.WARN):
            vitals_verdict.status = SignalStatus.UNCERTAIN
            sensors_csv = ", ".join(degraded_sensors)
            vitals_verdict.reasons.append(
                f"Sensor signal quality check degraded during acquisition ({sensors_csv})"
            )

        result = fuse_screening_signals(
            session_id=session.session_id,
            surgeon_id=session.surgeon_id,
            thresholds=cfg,
            fatigue_verdict=evaluate_fatigue_verdict(fatigue_pred, raw_features=eye_features),
            stress_verdict=evaluate_stress_verdict(stress_pred, vitals=avg_vitals),
            vitals_verdict=vitals_verdict,
            tremor_verdict=evaluate_tremor_verdict(tremor_res, cfg),
        )
        outcome = apply_response_policy(
            result,
            roster=state.cloud.list_roster(),
            thresholds=cfg,
            sync_queue=state.sync_queue,
            event_logger=state.event_logger,
            cloud_client=state.cloud,
            surgeon_specialty=_look_up_surgeon_specialty(state, session.surgeon_id),
        )
        session.result = outcome.result
        session.stage = AssessmentStage.RESULT
    except asyncio.CancelledError:
        LOGGER.info("Screening session %s cancelled", session.session_id)
        raise
    except Exception as exc:  # noqa: BLE001
        LOGGER.exception("Screening session %s failed unexpectedly: %s", session.session_id, exc)
        session.stage = AssessmentStage.ABORTED
        state.event_logger.log_assessment_event(
            session.session_id,
            session.stage.value,
            {"error": str(exc)},
        )
