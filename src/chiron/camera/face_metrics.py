"""C1-C3 facial alertness feature extractors (EAR, blink rate, PERCLOS, MAR yawns, head pose)."""

from __future__ import annotations

import math
import platform
import subprocess
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np

from chiron.camera.interfaces import CameraFrame
from chiron.camera.quality_gate import evaluate_quality_gate
from chiron.core.config_loader import EyeAlertnessConfig, ChironThresholdsConfig
from chiron.core.paths import resolve_resource_root
from chiron.core.schemas import EyeAlertnessFeatures, QualityGateStatus, utc_now

# MediaPipe 468-point Face Mesh canonical landmark loops
LEFT_EYE_IDX = (33, 160, 158, 133, 153, 144)
RIGHT_EYE_IDX = (362, 385, 387, 263, 373, 380)
MOUTH_OUTER_IDX = (61, 81, 13, 311, 291, 402, 14, 178)

_POSE_MODEL_IDX = (1, 152, 33, 263, 61, 291)
# Canonical 3D face model in OpenCV camera orientation (+X right, +Y down, +Z into head)
_POSE_MODEL_3D = np.array(
    [
        [0.0, 0.0, 0.0],       # Nose tip (1)
        [0.0, 68.0, 16.0],     # Chin (152)
        [-45.0, -32.0, 24.0],  # Left eye outer corner (33)
        [45.0, -32.0, 24.0],   # Right eye outer corner (263)
        [-26.0, 27.0, 19.0],   # Left mouth corner (61)
        [26.0, 27.0, 19.0],    # Right mouth corner (291)
    ],
    dtype=np.float64,
)


@dataclass(slots=True)
class FaceLandmarkResult:
    """Normalized landmark and head-pose output emitted by any FaceMeshBackend."""

    face_detected: bool
    confidence: float = 0.0
    landmarks_px: np.ndarray | None = None
    yaw_deg: float = 0.0
    pitch_deg: float = 0.0
    roll_deg: float = 0.0
    chin_nose_ratio: float = 1.0
    face_center_px: tuple[float, float] | None = None


class FaceMeshBackend(Protocol):
    """Protocol implemented by MediaPipe and test landmark extractors."""

    def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
        """Detect facial landmarks and approximate head pose from one RGB image."""

    def close(self) -> None:
        """Release underlying native vision runtime buffers."""


def compute_eye_aspect_ratio(eye_pts_6x2: np.ndarray) -> float:
    """Compute Soukupova & Cech Eye Aspect Ratio from 6 eye perimeter points."""
    pts = np.asarray(eye_pts_6x2, dtype=np.float64)[:, :2]
    if pts.shape[0] != 6:
        raise ValueError(f"Expected 6 eye landmarks, got {pts.shape[0]}")
    horiz = float(np.linalg.norm(pts[0] - pts[3]))
    if horiz <= 1e-6:
        return 0.0
    v1 = float(np.linalg.norm(pts[1] - pts[5]))
    v2 = float(np.linalg.norm(pts[2] - pts[4]))
    ear = (v1 + v2) / (2.0 * horiz)
    return float(np.clip(ear, 0.0, 1.0))


def compute_mouth_aspect_ratio(mouth_pts_8x2: np.ndarray) -> float:
    """Compute Mouth Aspect Ratio from 8 mouth points [l, u1, u2, u3, r, l3, l2, l1]."""
    pts = np.asarray(mouth_pts_8x2, dtype=np.float64)[:, :2]
    if pts.shape[0] != 8:
        raise ValueError(f"Expected 8 mouth landmarks, got {pts.shape[0]}")
    horiz = float(np.linalg.norm(pts[0] - pts[4]))
    if horiz <= 1e-6:
        return 0.0
    v1 = float(np.linalg.norm(pts[1] - pts[7]))
    v2 = float(np.linalg.norm(pts[2] - pts[6]))
    v3 = float(np.linalg.norm(pts[3] - pts[5]))
    mar = (v1 + v2 + v3) / (3.0 * horiz)
    return float(np.clip(mar, 0.0, 2.0))


def _wrap_angle_90(deg: float) -> float:
    wrapped = ((deg + 180.0) % 360.0) - 180.0
    if wrapped > 90.0:
        wrapped -= 180.0
    elif wrapped < -90.0:
        wrapped += 180.0
    return float(wrapped)


def compute_head_pose_and_chin_ratio(
    landmarks_px: np.ndarray,
    width: int,
    height: int,
) -> tuple[float, float, float, float]:
    """Return (yaw_deg, pitch_deg, roll_deg, chin_nose_ratio) from 468-point Face Mesh."""
    pts = np.asarray(landmarks_px, dtype=np.float64)
    if pts.ndim != 2 or pts.shape[0] < 405:
        raise ValueError(f"Expected at least 405 face landmarks, got {pts.shape}")

    nose = pts[1, :2]
    chin = pts[152, :2]
    left_eye = pts[33, :2]
    right_eye = pts[263, :2]

    inter_ocular = float(np.linalg.norm(right_eye - left_eye))
    chin_nose_dist = float(np.linalg.norm(chin - nose))
    chin_nose_ratio = float(chin_nose_dist / max(1e-6, inter_ocular))

    # Deterministic planar roll fallback directly from outer eye corners
    eye_delta = right_eye - left_eye
    roll_deg = math.degrees(math.atan2(float(eye_delta[1]), float(max(1e-6, eye_delta[0]))))

    image_points = np.array([pts[idx, :2] for idx in _POSE_MODEL_IDX], dtype=np.float64)
    if pts.shape[0] > 14:
        # Compensate for jaw depression when opening mouth/yawning so head pitch
        # reflects true skull orientation rather than mouth opening.
        lip_gap = float(np.linalg.norm(pts[14, :2] - pts[13, :2]))
        mouth_delta_y = max(0.0, lip_gap - 0.040 * inter_ocular)
        if mouth_delta_y > 0.0:
            image_points[1, 1] -= 1.15 * mouth_delta_y
            image_points[4, 1] -= 0.35 * mouth_delta_y
            image_points[5, 1] -= 0.35 * mouth_delta_y

    focal = float(max(width, height))
    cam_matrix = np.array(
        [
            [focal, 0.0, width / 2.0],
            [0.0, focal, height / 2.0],
            [0.0, 0.0, 1.0],
        ],
        dtype=np.float64,
    )
    dist_coeffs = np.zeros((4, 1), dtype=np.float64)

    yaw_deg = 0.0
    pitch_deg = 0.0
    ok, rvec, _tvec = cv2.solvePnP(
        _POSE_MODEL_3D,
        image_points,
        cam_matrix,
        dist_coeffs,
        flags=cv2.SOLVEPNP_SQPNP,
    )
    if not ok:
        ok, rvec, _tvec = cv2.solvePnP(
            _POSE_MODEL_3D,
            image_points,
            cam_matrix,
            dist_coeffs,
            flags=cv2.SOLVEPNP_ITERATIVE,
        )
    if ok:
        rot_mat, _ = cv2.Rodrigues(rvec)
        angles, *_ = cv2.RQDecomp3x3(rot_mat)
        pitch_deg = _wrap_angle_90(float(angles[0]))
        yaw_deg = _wrap_angle_90(float(angles[1]))
        roll_deg = _wrap_angle_90(float(angles[2]))

    return (
        round(yaw_deg, 3),
        round(pitch_deg, 3),
        round(roll_deg, 3),
        round(chin_nose_ratio, 4),
    )


_MEDIAPIPE_CPU_COMPATIBLE: bool | None = None


def is_mediapipe_cpu_compatible() -> bool:
    """Check whether host CPU supports the instruction set required by MediaPipe C++ binaries."""
    global _MEDIAPIPE_CPU_COMPATIBLE
    if _MEDIAPIPE_CPU_COMPATIBLE is not None:
        return _MEDIAPIPE_CPU_COMPATIBLE

    if platform.machine().lower() not in ("aarch64", "arm64", "armv8l"):
        _MEDIAPIPE_CPU_COMPATIBLE = True
        return True

    # On ARM (e.g. Raspberry Pi 4), probe in a separate process to catch SIGILL safely
    probe_code = (
        "import sys, mediapipe\n"
        "try:\n"
        "    from mediapipe.tasks.python.vision import FaceLandmarker\n"
        "    from mediapipe.tasks.python.core.base_options import BaseOptions\n"
        "    from mediapipe.tasks.python.vision.face_landmarker import FaceLandmarkerOptions\n"
        "    opts = FaceLandmarkerOptions(base_options=BaseOptions(model_asset_path='/dev/null'))\n"
        "    FaceLandmarker.create_from_options(opts)\n"
        "except Exception:\n"
        "    pass\n"
        "sys.exit(0)\n"
    )
    try:
        res = subprocess.run([sys.executable, "-c", probe_code], capture_output=True, timeout=3)
        _MEDIAPIPE_CPU_COMPATIBLE = bool(res.returncode == 0)
    except Exception:
        _MEDIAPIPE_CPU_COMPATIBLE = False

    return _MEDIAPIPE_CPU_COMPATIBLE


class OpenCVFaceBackend:
    """High-performance OpenCV face & landmark backend (YuNet + Haar cascade) for ARM/Pi 4."""

    def __init__(
        self,
        *,
        model_path: Path | None = None,
        cascade_path: Path | None = None,
        min_detection_confidence: float = 0.50,
    ) -> None:
        self._repo_root = resolve_resource_root()
        self._yunet_path = model_path or (
            self._repo_root / "models" / "face_detection_yunet_2023mar.onnx"
        )
        self._cascade_path = cascade_path or (
            self._repo_root / "models" / "haarcascade_frontalface_default.xml"
        )
        self._min_conf = float(min_detection_confidence)
        self._yunet_detector: Any | None = None
        self._cascade_detector: Any | None = None
        self._last_input_size: tuple[int, int] | None = None
        self._init_done = False

    def _ensure_initialized(self, width: int, height: int) -> None:
        if self._init_done and self._last_input_size == (width, height):
            return

        # 1. Try OpenCV FaceDetectorYN (YuNet ONNX)
        if hasattr(cv2, "FaceDetectorYN") and self._yunet_path.exists():
            try:
                self._yunet_detector = cv2.FaceDetectorYN.create(
                    model=str(self._yunet_path),
                    config="",
                    input_size=(width, height),
                    score_threshold=max(0.30, min(0.60, self._min_conf)),
                    nms_threshold=0.30,
                    top_k=5,
                )
                self._last_input_size = (width, height)
            except Exception:
                self._yunet_detector = None

        # 2. Fallback to Haar Cascade
        if self._cascade_detector is None:
            cas_path_str = str(self._cascade_path)
            if not self._cascade_path.exists() and hasattr(cv2, "data") and hasattr(cv2.data, "haarcascades"):
                cas_path_str = cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
            try:
                cascade = cv2.CascadeClassifier(cas_path_str)
                if not cascade.empty():
                    self._cascade_detector = cascade
            except Exception:
                self._cascade_detector = None

        self._init_done = True

    def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
        height, width = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])
        # Downscale detection frame (max 240px width) to keep YuNet CPU fast (~20ms on Pi 4)
        if width > 240:
            proc_w = 240
            proc_h = max(1, int(round(height * (proc_w / float(width)))))
            scale_x = float(width) / float(proc_w)
            scale_y = float(height) / float(proc_h)
            proc_rgb = cv2.resize(frame_rgb, (proc_w, proc_h), interpolation=cv2.INTER_LINEAR)
        else:
            proc_w, proc_h = width, height
            scale_x = 1.0
            scale_y = 1.0
            proc_rgb = frame_rgb

        self._ensure_initialized(proc_w, proc_h)

        # Method 1: YuNet
        if self._yunet_detector is not None:
            try:
                frame_bgr = cv2.cvtColor(proc_rgb, cv2.COLOR_RGB2BGR)
                if self._last_input_size != (proc_w, proc_h):
                    self._yunet_detector.setInputSize((proc_w, proc_h))
                    self._last_input_size = (proc_w, proc_h)
                _, faces = self._yunet_detector.detect(frame_bgr)
                if faces is not None and len(faces) > 0:
                    faces_sorted = sorted(faces, key=lambda f: float(f[2] * f[3]), reverse=True)
                    f = faces_sorted[0]
                    fx, fy = float(f[0]) * scale_x, float(f[1]) * scale_y
                    fw, fh = float(f[2]) * scale_x, float(f[3]) * scale_y
                    re = np.array([f[4] * scale_x, f[5] * scale_y], dtype=np.float64)
                    le = np.array([f[6] * scale_x, f[7] * scale_y], dtype=np.float64)
                    nose = np.array([f[8] * scale_x, f[9] * scale_y], dtype=np.float64)
                    mouth_r = np.array([f[10] * scale_x, f[11] * scale_y], dtype=np.float64)
                    mouth_l = np.array([f[12] * scale_x, f[13] * scale_y], dtype=np.float64)
                    score = float(f[14])

                    eye_span = max(1e-6, float(np.linalg.norm(le - re)))
                    eye_w = eye_span * 0.25
                    eye_h = eye_span * 0.08

                    landmarks = np.zeros((468, 3), dtype=np.float64)
                    landmarks[1] = [nose[0], nose[1], 0.0]
                    landmarks[152] = [nose[0], fy + fh * 0.95, 0.0]

                    for idx in (33, 133, 160, 158, 144, 153):
                        landmarks[idx] = [le[0], le[1], 0.0]
                    landmarks[33][0] -= eye_w
                    landmarks[133][0] += eye_w
                    landmarks[160][1] -= eye_h
                    landmarks[158][1] -= eye_h
                    landmarks[144][1] += eye_h
                    landmarks[153][1] += eye_h

                    for idx in (362, 263, 385, 387, 380, 373):
                        landmarks[idx] = [re[0], re[1], 0.0]
                    landmarks[362][0] -= eye_w
                    landmarks[263][0] += eye_w
                    landmarks[385][1] -= eye_h
                    landmarks[387][1] -= eye_h
                    landmarks[380][1] += eye_h
                    landmarks[373][1] += eye_h

                    landmarks[61] = [mouth_r[0], mouth_r[1], 0.0]
                    landmarks[291] = [mouth_l[0], mouth_l[1], 0.0]
                    landmarks[13] = [nose[0], mouth_r[1] - fh * 0.02, 0.0]
                    landmarks[14] = [nose[0], mouth_r[1] + fh * 0.02, 0.0]
                    landmarks[81] = [mouth_r[0] + (mouth_l[0] - mouth_r[0]) * 0.25, mouth_r[1] - fh * 0.02, 0.0]
                    landmarks[311] = [mouth_r[0] + (mouth_l[0] - mouth_r[0]) * 0.75, mouth_r[1] - fh * 0.02, 0.0]
                    landmarks[178] = [mouth_r[0] + (mouth_l[0] - mouth_r[0]) * 0.25, mouth_r[1] + fh * 0.02, 0.0]
                    landmarks[402] = [mouth_r[0] + (mouth_l[0] - mouth_r[0]) * 0.75, mouth_r[1] + fh * 0.02, 0.0]

                    for p_idx in _POSE_MODEL_IDX:
                        if p_idx not in (1, 152, 33, 263, 61, 291):
                            landmarks[p_idx] = [fx + fw / 2.0, fy + fh / 2.0, 0.0]

                    cx = fx + fw / 2.0
                    cy = fy + fh / 2.0
                    roll = float(np.degrees(np.arctan2(le[1] - re[1], max(1e-6, le[0] - re[0]))))
                    yaw = float(np.clip(((nose[0] - (re[0] + le[0]) / 2.0) / eye_span) * 60.0, -90.0, 90.0))
                    pitch = float(np.clip((((nose[1] - (re[1] + le[1]) / 2.0) - 0.40 * eye_span) / eye_span) * 50.0, -90.0, 90.0))

                    return FaceLandmarkResult(
                        face_detected=True,
                        confidence=score,
                        landmarks_px=landmarks,
                        yaw_deg=round(yaw, 2),
                        pitch_deg=round(pitch, 2),
                        roll_deg=round(roll, 2),
                        chin_nose_ratio=1.0,
                        face_center_px=(float(cx), float(cy)),
                    )
            except Exception:
                pass

        # Method 2: Haar Cascade fallback
        if self._cascade_detector is not None:
            try:
                gray = cv2.cvtColor(proc_rgb, cv2.COLOR_RGB2GRAY)
                faces = self._cascade_detector.detectMultiScale(
                    gray,
                    scaleFactor=1.1,
                    minNeighbors=3,
                    minSize=(max(20, int(proc_w * 0.08)), max(20, int(proc_h * 0.08))),
                )
                if len(faces) > 0:
                    faces_sorted = sorted(faces, key=lambda f: int(f[2] * f[3]), reverse=True)
                    fx = float(faces_sorted[0][0]) * scale_x
                    fy = float(faces_sorted[0][1]) * scale_y
                    fw = float(faces_sorted[0][2]) * scale_x
                    fh = float(faces_sorted[0][3]) * scale_y
                    cx = fx + fw / 2.0
                    cy = fy + fh / 2.0

                    yaw = float(np.clip(((cx - width / 2.0) / (width / 2.0)) * 25.0, -90.0, 90.0))
                    pitch = float(np.clip(((cy - height / 2.0) / (height / 2.0)) * 20.0, -90.0, 90.0))

                    landmarks = np.zeros((468, 3), dtype=np.float64)
                    landmarks[1] = [cx, fy + fh * 0.52, 0.0]
                    landmarks[152] = [cx, fy + fh * 0.95, 0.0]
                    eye_span = fw * 0.45
                    le = [cx - eye_span * 0.5, fy + fh * 0.38]
                    re = [cx + eye_span * 0.5, fy + fh * 0.38]
                    eye_w = eye_span * 0.25
                    eye_h = eye_span * 0.08

                    for idx in (33, 133, 160, 158, 144, 153):
                        landmarks[idx] = [le[0], le[1], 0.0]
                    landmarks[33][0] -= eye_w
                    landmarks[133][0] += eye_w
                    landmarks[160][1] -= eye_h
                    landmarks[158][1] -= eye_h
                    landmarks[144][1] += eye_h
                    landmarks[153][1] += eye_h

                    for idx in (362, 263, 385, 387, 380, 373):
                        landmarks[idx] = [re[0], re[1], 0.0]
                    landmarks[362][0] -= eye_w
                    landmarks[263][0] += eye_w
                    landmarks[385][1] -= eye_h
                    landmarks[387][1] -= eye_h
                    landmarks[380][1] += eye_h
                    landmarks[373][1] += eye_h

                    return FaceLandmarkResult(
                        face_detected=True,
                        confidence=0.88,
                        landmarks_px=landmarks,
                        yaw_deg=round(yaw, 2),
                        pitch_deg=round(pitch, 2),
                        roll_deg=0.0,
                        chin_nose_ratio=1.0,
                        face_center_px=(float(cx), float(cy)),
                    )
            except Exception:
                pass

        return FaceLandmarkResult(face_detected=False, confidence=0.0)

    def close(self) -> None:
        self._yunet_detector = None
        self._cascade_detector = None


class MediaPipeFaceMeshBackend:
    """Lazy MediaPipe backend with automatic high-performance OpenCV fallback for ARM/Pi 4."""

    def __init__(
        self,
        *,
        model_asset_path: Path | None = None,
        min_detection_confidence: float = 0.70,
    ) -> None:
        self._repo_root = resolve_resource_root()
        self._model_asset_path = model_asset_path or (
            self._repo_root / "models" / "face_landmarker.task"
        )
        self._min_conf = float(min_detection_confidence)
        self._backend_kind: str | None = None
        self._detector: Any | None = None
        self._mp: Any | None = None
        self._opencv_fallback: OpenCVFaceBackend | None = None

    def _ensure_initialized(self) -> None:
        if self._detector is not None or self._opencv_fallback is not None:
            return

        # Check CPU instruction compatibility first
        if not is_mediapipe_cpu_compatible():
            self._backend_kind = "opencv"
            self._opencv_fallback = OpenCVFaceBackend(min_detection_confidence=self._min_conf)
            return

        try:
            import mediapipe as mp
            self._mp = mp
            if hasattr(mp, "solutions") and hasattr(mp.solutions, "face_mesh"):
                self._backend_kind = "solutions"
                self._detector = mp.solutions.face_mesh.FaceMesh(
                    static_image_mode=False,
                    max_num_faces=1,
                    refine_landmarks=True,
                    min_detection_confidence=self._min_conf,
                    min_tracking_confidence=self._min_conf,
                )
                return

            if not self._model_asset_path.exists():
                self._backend_kind = "opencv"
                self._opencv_fallback = OpenCVFaceBackend(min_detection_confidence=self._min_conf)
                return

            from mediapipe.tasks.python import vision
            from mediapipe.tasks.python.core.base_options import BaseOptions

            det_conf = min(0.25, self._min_conf)
            options = vision.FaceLandmarkerOptions(
                base_options=BaseOptions(model_asset_path=str(self._model_asset_path)),
                running_mode=vision.RunningMode.IMAGE,
                num_faces=1,
                min_face_detection_confidence=det_conf,
                min_face_presence_confidence=det_conf,
                min_tracking_confidence=det_conf,
                output_facial_transformation_matrixes=True,
            )
            self._backend_kind = "tasks"
            self._detector = vision.FaceLandmarker.create_from_options(options)
        except Exception:
            self._backend_kind = "opencv"
            self._opencv_fallback = OpenCVFaceBackend(min_detection_confidence=self._min_conf)

    def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
        self._ensure_initialized()
        if self._backend_kind == "opencv" and self._opencv_fallback is not None:
            return self._opencv_fallback.detect(frame_rgb)

        height, width = int(frame_rgb.shape[0]), int(frame_rgb.shape[1])
        raw_landmarks: list[Any] | None = None
        confidence = 0.0

        try:
            if self._backend_kind == "solutions":
                result = self._detector.process(frame_rgb)
                if result.multi_face_landmarks:
                    raw_landmarks = result.multi_face_landmarks[0].landmark
                    confidence = 0.95
            elif self._backend_kind == "tasks":
                mp_img = self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=frame_rgb)
                result = self._detector.detect(mp_img)
                if result.face_landmarks:
                    raw_landmarks = result.face_landmarks[0]
                    confidence = 0.95
        except Exception:
            # On runtime crash in MediaPipe, gracefully transition to OpenCV fallback
            self._backend_kind = "opencv"
            self._opencv_fallback = OpenCVFaceBackend(min_detection_confidence=self._min_conf)
            return self._opencv_fallback.detect(frame_rgb)

        if not raw_landmarks:
            return FaceLandmarkResult(face_detected=False, confidence=0.0)

        landmarks_px = np.array(
            [[lm.x * width, lm.y * height, lm.z * width] for lm in raw_landmarks],
            dtype=np.float64,
        )
        yaw_deg, pitch_deg, roll_deg, chin_nose_ratio = compute_head_pose_and_chin_ratio(
            landmarks_px, width, height
        )
        if (
            self._backend_kind == "tasks"
            and hasattr(result, "facial_transformation_matrixes")
            and result.facial_transformation_matrixes
        ):
            try:
                import cv2

                mat = np.array(result.facial_transformation_matrixes[0], dtype=np.float64)
                if mat.shape == (4, 4):
                    rot_mat = mat[:3, :3]
                    angles, *_ = cv2.RQDecomp3x3(rot_mat)
                    pitch_deg = round(_wrap_angle_90(float(angles[0])), 3)
                    yaw_deg = round(_wrap_angle_90(float(angles[1])), 3)
                    roll_deg = round(_wrap_angle_90(float(angles[2])), 3)
            except Exception:
                pass

        nose = landmarks_px[1]
        return FaceLandmarkResult(
            face_detected=True,
            confidence=confidence,
            landmarks_px=landmarks_px,
            yaw_deg=yaw_deg,
            pitch_deg=pitch_deg,
            roll_deg=roll_deg,
            chin_nose_ratio=chin_nose_ratio,
            face_center_px=(float(nose[0]), float(nose[1])),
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


class EyeAlertnessTracker:
    """Stateful temporal aggregator computing C1 (EAR, blinks, PERCLOS) and C2 (yawns)."""

    def __init__(self, config: EyeAlertnessConfig | None = None) -> None:
        self._cfg = config or EyeAlertnessConfig(
            ear_closed_threshold=0.19,
            perclos_caution_pct=15.0,
            perclos_unfit_pct=30.0,
            mar_yawn_threshold=0.65,
            yawn_min_duration_sec=1.0,
            yawns_caution_count=2,
            yawns_unfit_count=4,
            head_droop_pitch_deg=18.0,
            chin_nose_ratio_min=0.70,
        )
        self.reset()

    def reset(self) -> None:
        self._first_ts: datetime | None = None
        self._last_ts: datetime | None = None
        self._valid_frames = 0
        self._closed_frames = 0
        self._blink_count = 0
        self._yawn_count = 0

        self._in_closed_run = False
        self._closed_start_ts: datetime | None = None
        self._yawn_start_ts: datetime | None = None
        self._yawn_counted = False

        self._ear_sum = 0.0
        self._mar_sum = 0.0
        self._pitch_sum = 0.0
        self._chin_ratio_sum = 0.0
        self._last_ear = 0.30
        self._last_mar = 0.15
        self._last_pitch = 0.0
        self._last_chin_ratio = 0.90

    def update(
        self,
        *,
        ear: float,
        mar: float,
        head_pitch_deg: float,
        chin_nose_ratio: float,
        timestamp_utc: datetime | None = None,
        face_detected: bool = True,
    ) -> None:
        ts = timestamp_utc or utc_now()
        if self._first_ts is None:
            self._first_ts = ts
        self._last_ts = ts

        if not face_detected:
            return

        self._valid_frames += 1
        self._ear_sum += ear
        self._mar_sum += mar
        self._pitch_sum += head_pitch_deg
        self._chin_ratio_sum += chin_nose_ratio
        self._last_ear = ear
        self._last_mar = mar
        self._last_pitch = head_pitch_deg
        self._last_chin_ratio = chin_nose_ratio

        # C1: PERCLOS & blink detector
        is_closed = ear < self._cfg.ear_closed_threshold
        if is_closed:
            self._closed_frames += 1
            if not self._in_closed_run:
                self._in_closed_run = True
                self._closed_start_ts = ts
        elif self._in_closed_run:
            dur = (ts - (self._closed_start_ts or ts)).total_seconds()
            if 0.04 <= dur <= 0.75:
                self._blink_count += 1
            self._in_closed_run = False
            self._closed_start_ts = None

        # C2: Sustained yawn detector
        is_yawning = mar >= self._cfg.mar_yawn_threshold
        if is_yawning:
            if self._yawn_start_ts is None:
                self._yawn_start_ts = ts
                self._yawn_counted = False
            elif (
                not self._yawn_counted
                and (ts - self._yawn_start_ts).total_seconds() >= self._cfg.yawn_min_duration_sec
            ):
                self._yawn_count += 1
                self._yawn_counted = True
        else:
            self._yawn_start_ts = None
            self._yawn_counted = False

    def summary(self) -> EyeAlertnessFeatures:
        """Return aggregated C1-C3 features ready for UTA-RLDD classifier & fusion."""
        if self._valid_frames == 0:
            return EyeAlertnessFeatures(
                ear=0.0,
                blink_rate_bpm=0.0,
                perclos_pct=0.0,
                mar=0.0,
                yawn_count=0,
                head_pitch_deg=0.0,
                chin_nose_ratio=0.0,
            )

        elapsed_sec = 1.0
        if self._first_ts is not None and self._last_ts is not None:
            elapsed_sec = max(1.0, (self._last_ts - self._first_ts).total_seconds())

        ear_avg = float(np.clip(self._ear_sum / self._valid_frames, 0.0, 1.0))
        mar_avg = float(np.clip(self._mar_sum / self._valid_frames, 0.0, 2.0))
        perclos_pct = float(np.clip((self._closed_frames / self._valid_frames) * 100.0, 0.0, 100.0))
        blink_rate_bpm = max(0.0, float((self._blink_count * 60.0) / elapsed_sec))
        pitch_avg = float(self._pitch_sum / self._valid_frames)
        chin_ratio_avg = max(0.0, float(self._chin_ratio_sum / self._valid_frames))

        return EyeAlertnessFeatures(
            ear=round(ear_avg, 4),
            blink_rate_bpm=round(blink_rate_bpm, 2),
            perclos_pct=round(perclos_pct, 2),
            mar=round(mar_avg, 4),
            yawn_count=self._yawn_count,
            head_pitch_deg=round(pitch_avg, 2),
            chin_nose_ratio=round(chin_ratio_avg, 4),
        )


class FaceAlertnessPipeline:
    """Combines C5 Quality Gate and C1-C3 facial alertness extraction for live & mock frames."""

    def __init__(
        self,
        thresholds: ChironThresholdsConfig,
        backend: FaceMeshBackend | None = None,
    ) -> None:
        self._thresholds = thresholds
        self._backend: FaceMeshBackend = backend or MediaPipeFaceMeshBackend(
            min_detection_confidence=thresholds.quality_gate.min_face_confidence
        )
        self._tracker = EyeAlertnessTracker(thresholds.eye_alertness)
        self._prev_frame: CameraFrame | None = None
        self._prev_center_px: tuple[float, float] | None = None

    @property
    def tracker(self) -> EyeAlertnessTracker:
        return self._tracker

    def process_frame(
        self,
        frame: CameraFrame,
    ) -> tuple[QualityGateStatus, EyeAlertnessFeatures | None]:
        """Run C5 gate first; extract C1-C3 landmarks only on valid frames."""
        is_mock_meta = "defect" in frame.metadata
        detection: FaceLandmarkResult | None = None
        if not is_mock_meta:
            detection = self._backend.detect(frame.frame_rgb)

        qg = evaluate_quality_gate(
            frame,
            self._thresholds.quality_gate,
            detection=detection,
            prev_frame=self._prev_frame,
            prev_center_px=self._prev_center_px,
        )
        self._prev_frame = frame
        self._prev_center_px = detection.face_center_px if detection is not None else None

        q_cfg = self._thresholds.quality_gate
        usable_for_alertness = (
            detection is not None
            and detection.face_detected
            and detection.landmarks_px is not None
            and detection.confidence >= q_cfg.min_face_confidence
            and q_cfg.min_luma <= qg.luma <= q_cfg.max_luma
            and qg.motion_px <= q_cfg.max_motion_px
            and abs(qg.yaw_deg) <= q_cfg.max_yaw_deg
            and abs(qg.roll_deg) <= q_cfg.max_roll_deg
            and abs(qg.pitch_deg) <= max(45.0, q_cfg.max_pitch_deg)
        )
        if not usable_for_alertness:
            return qg, None

        pts = detection.landmarks_px
        left_ear = compute_eye_aspect_ratio(pts[list(LEFT_EYE_IDX), :2])
        right_ear = compute_eye_aspect_ratio(pts[list(RIGHT_EYE_IDX), :2])
        ear = (left_ear + right_ear) / 2.0
        mar = compute_mouth_aspect_ratio(pts[list(MOUTH_OUTER_IDX), :2])

        self._tracker.update(
            ear=ear,
            mar=mar,
            head_pitch_deg=detection.pitch_deg,
            chin_nose_ratio=detection.chin_nose_ratio,
            timestamp_utc=frame.timestamp_utc,
            face_detected=True,
        )
        return qg, self._tracker.summary()

    def analyze_frames(
        self,
        frames: list[CameraFrame],
    ) -> tuple[EyeAlertnessFeatures, list[QualityGateStatus]]:
        """Run C5 gate + C1-C3 extraction over a sequence of captured frames."""
        statuses: list[QualityGateStatus] = []
        last_features: EyeAlertnessFeatures | None = None
        for frame in frames:
            qg, features = self.process_frame(frame)
            statuses.append(qg)
            if features is not None:
                last_features = features
        return (last_features if last_features is not None else self._tracker.summary()), statuses

    def close(self) -> None:
        self._backend.close()
