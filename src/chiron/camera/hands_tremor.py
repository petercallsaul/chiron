"""C4 camera hand-steadiness tracking (MediaPipe Hands) and cross-check pipeline."""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import numpy as np

from chiron.camera.interfaces import CameraFrame
from chiron.core.config_loader import ChironThresholdsConfig
from chiron.core.paths import resolve_resource_root
from chiron.core.schemas import MockProfile, TremorResult, utc_now
from chiron.ml.tremor_fft import (
    DEFAULT_CAMERA_REF_POWER_NORM2,
    compute_fft_band_power,
    compute_gyro_tremor_power,
    evaluate_tremor_cross_check,
)

_WRIST_IDX = 0
_MIDDLE_MCP_IDX = 9
# Wrist + 5 fingertips tracked in 21-landmark MediaPipe Hands topology
_TRACKED_HAND_INDICES = (0, 4, 8, 12, 16, 20)

# Canonical 21-landmark MediaPipe Hands skeletal connections for HUD rendering
HAND_CONNECTIONS: tuple[tuple[int, int], ...] = (
    # Thumb
    (0, 1), (1, 2), (2, 3), (3, 4),
    # Index finger
    (0, 5), (5, 6), (6, 7), (7, 8),
    # Middle finger
    (9, 10), (10, 11), (11, 12),
    # Ring finger
    (13, 14), (14, 15), (15, 16),
    # Pinky finger
    (0, 17), (17, 18), (18, 19), (19, 20),
    # Palm knuckles & base
    (0, 9), (5, 9), (9, 13), (13, 17),
)


@dataclass(slots=True)
class HandLandmarkResult:
    """Normalized hand detection payload emitted by MediaPipe or test backends."""

    hand_detected: bool
    confidence: float = 0.0
    landmarks_px: np.ndarray | None = None


class HandLandmarkerBackend(Protocol):
    """Protocol implemented by MediaPipe Hands backends and unit-test stubs."""

    def detect(self, frame_rgb: np.ndarray) -> HandLandmarkResult:
        """Detect primary hand landmarks (21x3 pixel coordinates) from one RGB frame."""

    def close(self) -> None:
        """Release underlying native vision runtime resources."""


def extract_normalized_hand_point(landmarks_px: np.ndarray) -> tuple[float, float] | None:
    """Compute palm-scale normalized centroid (x/palm, y/palm) over wrist and fingertips."""
    pts = np.asarray(landmarks_px, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[0] < 21:
        return None
    scale_2d = float(np.linalg.norm(pts[_MIDDLE_MCP_IDX, :2] - pts[_WRIST_IDX, :2]))
    scale_3d = float(np.linalg.norm(pts[_MIDDLE_MCP_IDX, :] - pts[_WRIST_IDX, :]))
    palm_scale = scale_2d if scale_2d >= 1e-3 and np.isfinite(scale_2d) else scale_3d
    if palm_scale < 1e-3 or not np.isfinite(palm_scale):
        return None
    tracked = pts[list(_TRACKED_HAND_INDICES), :2]
    centroid = np.mean(tracked, axis=0) / palm_scale
    return float(centroid[0]), float(centroid[1])


def generate_mock_hand_landmarks(
    profile: MockProfile,
    t_sec: float,
    width: int = 640,
    height: int = 480,
) -> np.ndarray:
    """Synthesize a deterministic 21-point hand trajectory matching MockSensorSuite profiles."""
    if profile == MockProfile.UNFIT_TREMOR:
        amp_px, freq_hz = 6.0, 6.5
    elif profile == MockProfile.CAUTION_FATIGUE:
        amp_px, freq_hz = 0.5, 2.0
    elif profile == MockProfile.UNFIT_VITALS:
        amp_px, freq_hz = 0.8, 5.0
    else:
        amp_px, freq_hz = 0.25, 1.2

    palm_scale = 100.0
    cx, cy = width * 0.5, height * 0.62
    dx = amp_px * math.sin(2.0 * math.pi * freq_hz * t_sec)
    dy = 0.5 * amp_px * math.cos(2.0 * math.pi * freq_hz * t_sec)

    pts = np.zeros((21, 3), dtype=np.float64)
    pts[0] = [cx + dx, cy + dy, 0.0]
    pts[9] = [cx + dx, cy - palm_scale + dy, 0.0]
    for tip_idx, offset_x in ((4, -0.4), (8, -0.2), (12, 0.0), (16, 0.2), (20, 0.4)):
        pts[tip_idx] = [
            cx + offset_x * palm_scale + dx,
            cy - 1.6 * palm_scale + dy,
            0.0,
        ]
    return pts


class OpenCVHandBackend:
    """OpenCV DNN MediaPipe Palm + Handpose 21-joint tracker for ARM/Pi 4 and platforms without native MediaPipe."""

    def __init__(
        self,
        *,
        palm_model_path: Path | None = None,
        handpose_model_path: Path | None = None,
        min_detection_confidence: float = 0.40,
    ) -> None:
        self._min_conf = float(min_detection_confidence)
        repo_root = resolve_resource_root()
        models_dir = repo_root / "models"

        candidates_palm = [
            palm_model_path,
            models_dir / "palm_detection_mediapipe_2023feb.onnx",
            Path(__file__).resolve().parents[3] / "models" / "palm_detection_mediapipe_2023feb.onnx",
            Path("/home/pi/Cap/models/palm_detection_mediapipe_2023feb.onnx"),
        ]
        self._palm_path = next((p for p in candidates_palm if p is not None and p.is_file()), None)

        candidates_handpose = [
            handpose_model_path,
            models_dir / "handpose_estimation_mediapipe_2023feb.onnx",
            Path(__file__).resolve().parents[3] / "models" / "handpose_estimation_mediapipe_2023feb.onnx",
            Path("/home/pi/Cap/models/handpose_estimation_mediapipe_2023feb.onnx"),
        ]
        self._handpose_path = next((p for p in candidates_handpose if p is not None and p.is_file()), None)

        self._palm_detector: Any | None = None
        self._handpose_detector: Any | None = None
        self._init_error: str | None = None

        if self._palm_path and self._handpose_path:
            try:
                from chiron.camera.mp_palmdet import MPPalmDet
                from chiron.camera.mp_handpose import MPHandPose

                # Palm score threshold >= 0.55 strictly suppresses faces, torso, or background objects
                palm_threshold = max(0.55, self._min_conf)
                self._palm_detector = MPPalmDet(
                    modelPath=str(self._palm_path),
                    scoreThreshold=palm_threshold,
                    nmsThreshold=0.3,
                )
                self._handpose_detector = MPHandPose(
                    modelPath=str(self._handpose_path),
                    confThreshold=self._min_conf,
                )
            except Exception as exc:
                self._init_error = str(exc)

    def detect(self, frame_rgb: np.ndarray) -> HandLandmarkResult:
        if self._palm_detector is None or self._handpose_detector is None:
            return HandLandmarkResult(hand_detected=False, confidence=0.0, landmarks_px=None)

        import cv2

        frame_bgr = cv2.cvtColor(frame_rgb, cv2.COLOR_RGB2BGR)
        try:
            palms = self._palm_detector.infer(frame_bgr)
            if len(palms) == 0:
                return HandLandmarkResult(hand_detected=False, confidence=0.0, landmarks_px=None)

            best_pose = None
            best_conf = 0.0
            # Sort palms by score descending
            sorted_palms = sorted(palms, key=lambda p: float(p[-1]), reverse=True)
            for palm in sorted_palms:
                pose = self._handpose_detector.infer(frame_bgr, palm)
                if pose is not None:
                    conf = float(pose[-1])
                    if conf >= self._min_conf and conf > best_conf:
                        best_conf = conf
                        best_pose = pose
                        break

            if best_pose is None:
                return HandLandmarkResult(hand_detected=False, confidence=0.0, landmarks_px=None)

            landmarks_screen = best_pose[4:67].reshape(21, 3).astype(np.float64)
            return HandLandmarkResult(
                hand_detected=True,
                confidence=best_conf,
                landmarks_px=landmarks_screen,
            )
        except Exception:
            return HandLandmarkResult(hand_detected=False, confidence=0.0, landmarks_px=None)

    def close(self) -> None:
        self._palm_detector = None
        self._handpose_detector = None


class MediaPipeHandsBackend:
    """Lazy MediaPipe backend with automatic OpenCV fallback for ARM/Pi 4."""

    def __init__(
        self,
        *,
        model_asset_path: Path | None = None,
        min_detection_confidence: float = 0.40,
    ) -> None:
        self._repo_root = resolve_resource_root()
        self._model_asset_path = model_asset_path or (
            self._repo_root / "models" / "hand_landmarker.task"
        )
        self._min_conf = float(min_detection_confidence)
        self._backend_kind: str | None = None
        self._detector: Any | None = None
        self._mp: Any | None = None
        self._opencv_fallback: OpenCVHandBackend | None = None

    def _ensure_initialized(self) -> None:
        if self._detector is not None or self._opencv_fallback is not None:
            return

        models_dir = self._repo_root / "models"
        palm_onnx = models_dir / "palm_detection_mediapipe_2023feb.onnx"
        hand_onnx = models_dir / "handpose_estimation_mediapipe_2023feb.onnx"

        from chiron.camera.face_metrics import is_mediapipe_cpu_compatible

        # Prefer OpenCV Zoo ONNX on ARMv8/Pi or whenever the verified ONNX models are present
        if not is_mediapipe_cpu_compatible() or (palm_onnx.is_file() and hand_onnx.is_file()):
            self._backend_kind = "opencv"
            self._opencv_fallback = OpenCVHandBackend(
                palm_model_path=palm_onnx if palm_onnx.is_file() else None,
                handpose_model_path=hand_onnx if hand_onnx.is_file() else None,
                min_detection_confidence=self._min_conf,
            )
            return

        try:
            import mediapipe as mp
            self._mp = mp
            conf = min(0.40, self._min_conf)
            if hasattr(mp, "solutions") and hasattr(mp.solutions, "hands"):
                self._backend_kind = "solutions"
                self._detector = mp.solutions.hands.Hands(
                    static_image_mode=False,
                    max_num_hands=1,
                    min_detection_confidence=conf,
                    min_tracking_confidence=conf,
                )
                return

            if not self._model_asset_path.exists():
                self._backend_kind = "opencv"
                self._opencv_fallback = OpenCVHandBackend(min_detection_confidence=self._min_conf)
                return

            from mediapipe.tasks.python import vision
            from mediapipe.tasks.python.core.base_options import BaseOptions

            options = vision.HandLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(self._model_asset_path)),
                running_mode=vision.RunningMode.IMAGE,
                num_hands=1,
                min_hand_detection_confidence=conf,
                min_hand_presence_confidence=conf,
                min_tracking_confidence=conf,
            )
            self._backend_kind = "tasks"
            self._detector = vision.HandLandmarker.create_from_options(options)
        except Exception:
            self._backend_kind = "opencv"
            self._opencv_fallback = OpenCVHandBackend(min_detection_confidence=self._min_conf)

    def detect(self, frame_rgb: np.ndarray) -> HandLandmarkResult:
        self._ensure_initialized()
        if self._backend_kind == "opencv" and self._opencv_fallback is not None:
            return self._opencv_fallback.detect(frame_rgb)

        height, width = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])

        # Downscale wide frames for high-rate MediaPipe inference (sub-20ms)
        if width > 640:
            import cv2
            scale = 640.0 / float(width)
            target_h = int(round(height * scale))
            proc_img = cv2.resize(frame_rgb, (640, target_h), interpolation=cv2.INTER_LINEAR)
        else:
            proc_img = frame_rgb

        raw_landmarks: list[Any] | None = None
        confidence = 0.0

        if self._backend_kind == "solutions":
            result = self._detector.process(proc_img)
            if result.multi_hand_landmarks:
                raw_landmarks = result.multi_hand_landmarks[0].landmark
                confidence = 0.92
        else:
            mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=proc_img)
            result = self._detector.detect(mp_img)
            if result.hand_landmarks:
                raw_landmarks = result.hand_landmarks[0]
                confidence = 0.92

        if not raw_landmarks:
            return HandLandmarkResult(hand_detected=False, confidence=0.0)

        landmarks_px = np.array(
            [[lm.x * width, lm.y * height, lm.z * width] for lm in raw_landmarks],
            dtype=np.float64,
        )
        return HandLandmarkResult(
            hand_detected=True,
            confidence=confidence,
            landmarks_px=landmarks_px,
        )

    def close(self) -> None:
        if self._detector is not None:
            try:
                self._detector.close()
            finally:
                self._detector = None
        if self._opencv_fallback is not None:
            try:
                self._opencv_fallback.close()
            finally:
                self._opencv_fallback = None


class HandsTremorTracker:
    """Accumulates palm-normalized hand trajectory points to score 4-12 Hz video tremor."""

    def __init__(
        self,
        *,
        sample_rate_hz: float = 30.0,
        band_hz: tuple[float, float] = (4.0, 12.0),
        reference_full_scale_power: float = DEFAULT_CAMERA_REF_POWER_NORM2,
    ) -> None:
        self._sample_rate_hz = float(sample_rate_hz)
        self._band_hz = band_hz
        self._ref_power = float(reference_full_scale_power)
        self.reset()

    def reset(self) -> None:
        self._total_frames = 0
        self._valid_points: list[tuple[float, float]] = []
        self._timestamps: list[datetime] = []

    def update(
        self,
        detection: HandLandmarkResult,
        *,
        timestamp_utc: datetime | None = None,
    ) -> None:
        self._total_frames += 1
        if not detection.hand_detected or detection.landmarks_px is None:
            return
        pt = extract_normalized_hand_point(detection.landmarks_px)
        if pt is None:
            return
        self._valid_points.append(pt)
        self._timestamps.append(timestamp_utc or utc_now())

    def compute_tremor_energy(self) -> tuple[float, float, bool]:
        """Return (normalized_camera_energy_0_to_1, dominant_freq_hz, camera_valid)."""
        if self._total_frames == 0 or len(self._valid_points) < 8:
            return 0.0, 0.0, False

        valid_ratio = len(self._valid_points) / float(self._total_frames)
        if valid_ratio < 0.50:
            return 0.0, 0.0, False

        series = np.asarray(self._valid_points, dtype=np.float64)
        target_fs = float(self._sample_rate_hz)

        # Uniform time-grid resampling when timestamps are available
        if len(self._timestamps) == len(self._valid_points) and len(self._timestamps) >= 8:
            t0 = self._timestamps[0]
            t_sec = np.array(
                [(ts - t0).total_seconds() for ts in self._timestamps], dtype=np.float64
            )
            span = t_sec[-1] - t_sec[0]
            if span > 0.20 and np.all(np.diff(t_sec) >= 0.0):
                strict_mask = np.concatenate(([True], np.diff(t_sec) > 1e-4))
                t_sub = t_sec[strict_mask]
                s_sub = series[strict_mask]
                if len(t_sub) >= 8 and (t_sub[-1] - t_sub[0]) > 0.20:
                    span = t_sub[-1] - t_sub[0]
                    effective_fs = float(len(t_sub) - 1) / span
                    target_fs = max(10.0, min(60.0, effective_fs))
                    n_uniform = max(8, int(round(span * target_fs)))
                    t_uniform = np.linspace(t_sub[0], t_sub[-1], n_uniform)
                    resampled = np.zeros((n_uniform, series.shape[1]), dtype=np.float64)
                    for col in range(series.shape[1]):
                        resampled[:, col] = np.interp(t_uniform, t_sub, s_sub[:, col])
                    series = resampled

        norm_energy, _raw_power, dom_freq = compute_fft_band_power(
            series,
            sample_rate_hz=target_fs,
            band_hz=self._band_hz,
            reference_full_scale_power=self._ref_power,
        )
        return round(norm_energy, 4), round(dom_freq, 3), True


class HandsTremorPipeline:
    """Coordinates C4 MediaPipe Hands tracking with MPU6050 FFT gyro tremor cross-check."""

    def __init__(
        self,
        thresholds: ChironThresholdsConfig,
        backend: HandLandmarkerBackend | None = None,
    ) -> None:
        self._thresholds = thresholds
        self._backend: HandLandmarkerBackend = backend or MediaPipeHandsBackend()

    def analyze_frames(
        self,
        frames: list[CameraFrame],
        gyro_xyz: np.ndarray,
        *,
        gyro_sample_rate_hz: float = 100.0,
        camera_fps: float = 30.0,
    ) -> TremorResult:
        """Analyze synchronized camera frames + gyro window and cross-check both modalities."""
        band = self._thresholds.tremor.band_hz
        gyro_arr = np.asarray(gyro_xyz, dtype=np.float64)
        gyro_valid = gyro_arr.ndim == 2 and gyro_arr.shape[0] >= 8 and gyro_arr.shape[1] == 3
        if gyro_valid:
            gyro_power, gyro_dom_freq = compute_gyro_tremor_power(
                gyro_arr,
                sample_rate_hz=gyro_sample_rate_hz,
                band_hz=band,
            )
        else:
            gyro_power, gyro_dom_freq = 0.0, 0.0

        tracker = HandsTremorTracker(sample_rate_hz=camera_fps, band_hz=band)
        for idx, frame in enumerate(frames):
            if "defect" in frame.metadata and isinstance(frame.metadata.get("mock_profile"), str):
                prof = MockProfile(str(frame.metadata["mock_profile"]))
                det = HandLandmarkResult(
                    hand_detected=True,
                    confidence=0.95,
                    landmarks_px=generate_mock_hand_landmarks(
                        prof,
                        t_sec=idx / max(1.0, camera_fps),
                        width=frame.width,
                        height=frame.height,
                    ),
                )
                tracker.update(det, timestamp_utc=None)
            else:
                det = self._backend.detect(frame.frame_rgb)
                tracker.update(det, timestamp_utc=frame.timestamp_utc)

        cam_energy, cam_dom_freq, cam_valid = tracker.compute_tremor_energy()
        dom_freq = gyro_dom_freq if gyro_valid and gyro_dom_freq > 0.0 else cam_dom_freq

        return evaluate_tremor_cross_check(
            gyro_band_power=gyro_power,
            camera_band_energy=cam_energy,
            dominant_freq_hz=dom_freq,
            thresholds=self._thresholds.tremor,
            camera_valid=cam_valid,
            gyro_valid=gyro_valid,
        )

    def close(self) -> None:
        self._backend.close()
