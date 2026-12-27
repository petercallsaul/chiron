"""FastAPI and WebSocket local sidecar server for the Chiron desktop application."""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import platform
import sys
import threading
import uuid
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from chiron import __version__
from chiron.api.screening_runner import (
    evaluate_live_quality_gate,
    read_camera_frame_locked,
    run_screening_session,
    warmup_vision_backends,
)
from chiron.camera.face_metrics import (
    LEFT_EYE_IDX,
    MOUTH_OUTER_IDX,
    RIGHT_EYE_IDX,
    FaceLandmarkResult,
)
from chiron.camera.hands_tremor import HAND_CONNECTIONS, HandLandmarkResult
from chiron.camera.interfaces import CameraFrame
from chiron.camera.manager import CameraManager
from chiron.cloud.firebase_client import FirebaseClient
from chiron.core.config_loader import (
    CalibrationOffsets,
    HardwarePinsConfig,
    ChironThresholdsConfig,
    load_calibration_offsets,
    load_hardware_pins_config,
    load_thresholds_config,
)
from chiron.core.logging_utils import AssessmentLogger
from chiron.core.paths import (
    load_runtime_dotenv,
    resolve_default_db_path,
    resolve_resource_root,
)
from chiron.core.schemas import (
    AlertRecord,
    AssessmentResult,
    AssessmentSession,
    AssessmentStage,
    CameraDefect,
    MockProfile,
    QualityGateStatus,
    RosterEntry,
    SensorType,
    SurgeonProfile,
    TelemetryFrame,
    VitalsReading,
    utc_now,
)
from chiron.core.sync_queue import OfflineSyncQueue
from chiron.ml.fatigue_inference import FatigueClassifier
from chiron.ml.stress_inference import StressClassifier
from chiron.sensors.manager import SensorSuiteManager

LOGGER = logging.getLogger(__name__)


class SessionStartRequest(BaseModel):
    surgeon_id: str
    time_scale: float = Field(default=1.0, ge=0.001, le=2.0)
    auto_advance: bool = True


class SessionConsentRequest(BaseModel):
    session_id: str
    accepted: bool


class SessionAbortRequest(BaseModel):
    session_id: str


class MockProfileRequest(BaseModel):
    profile: MockProfile
    camera_defect: CameraDefect | None = None


class AcknowledgeAlertRequest(BaseModel):
    acknowledged_by: str


class RuntimeModeRequest(BaseModel):
    camera_mode: str = Field(pattern=r"^(mock|opencv|picamera2|auto)$")
    sensor_mode: str | None = Field(default=None, pattern=r"^(mock|hardware)$")
    camera_index: int | None = Field(default=None, ge=0, le=16)
    persist: bool = True


class CloudConnectRequest(BaseModel):
    credentials_path: str | None = None
    project_id: str | None = None
    disconnect: bool = False


@dataclass
class _EngineState:
    mode: str
    sensor_mode: str
    camera_mode: str
    thresholds: ChironThresholdsConfig
    sync_queue: OfflineSyncQueue
    cloud: FirebaseClient
    sensors: SensorSuiteManager
    camera: CameraManager
    fatigue_clf: FatigueClassifier
    stress_clf: StressClassifier
    event_logger: AssessmentLogger
    resource_root: Path
    db_path: Path
    pins_config: HardwarePinsConfig | None = None
    calibration: CalibrationOffsets | None = None
    camera_ready: bool = True
    camera_error: str | None = None
    sensor_error: str | None = None
    face_backend: Any | None = None
    hand_backend: Any | None = None
    active_session: AssessmentSession | None = None
    active_time_scale: float = 1.0
    active_auto_advance: bool = True
    runner_task: asyncio.Task[None] | None = None
    camera_lock: threading.RLock = field(default_factory=threading.RLock)
    vision_lock: threading.RLock = field(default_factory=threading.RLock)
    sensor_lock: threading.RLock = field(default_factory=threading.RLock)
    vision_warming: bool = False
    latest_frame: CameraFrame | None = None
    latest_face: FaceLandmarkResult | None = None
    latest_hand: HandLandmarkResult | None = None
    latest_gate: QualityGateStatus | None = None
    latest_ear: float | None = None
    latest_mar: float | None = None
    latest_perclos_pct: float | None = None
    latest_head_pitch_deg: float | None = None
    latest_hand_detected: bool | None = None
    latest_rppg_hr_bpm: float | None = None
    last_gate_eval_utc: datetime = field(default_factory=utc_now)


def _compute_combined_mode(sensor_mode: str, camera_mode: str) -> str:
    if sensor_mode == "hardware" and camera_mode != "mock":
        return "hardware"
    if sensor_mode == "mock" and camera_mode == "mock":
        return "mock"
    return "hybrid"


def _load_runtime_prefs(prefs_path: Path) -> dict[str, Any]:
    if not prefs_path.is_file():
        return {}
    try:
        data = json.loads(prefs_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_runtime_prefs(prefs_path: Path, payload: dict[str, Any]) -> None:
    try:
        prefs_path.parent.mkdir(parents=True, exist_ok=True)
        prefs_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    except Exception as exc:
        LOGGER.warning("Unable to persist runtime preferences to %s: %s", prefs_path, exc)


def _health_payload(state: _EngineState) -> dict[str, Any]:
    cloud_diag = state.cloud.diagnostic_status()
    with state.sensor_lock:
        sensors_health = {
            stype.value: ok for stype, ok in state.sensors.health_check_all().items()
        }
    return {
        "status": "ok",
        "version": __version__,
        "mode": state.mode,
        "sensor_mode": state.sensor_mode,
        "sensor_error": state.sensor_error,
        "sensors_health": sensors_health,
        "camera_mode": state.camera_mode,
        "camera_name": state.camera.name,
        "camera_index": state.camera.device_index,
        "camera_ready": state.camera_ready,
        "camera_error": state.camera_error,
        "vision_warming": state.vision_warming,
        "vision_ready": bool(state.face_backend is not None and state.hand_backend is not None),
        "platform": platform.system().lower(),
        "pending_sync_count": state.sync_queue.count_pending(),
        "cloud_enabled": state.cloud.cloud_enabled,
        "cloud_project_id": cloud_diag["project_id"],
        "cloud_status": "admin_firestore" if state.cloud.cloud_enabled else "offline_mirror",
        "cloud_error": cloud_diag["last_error"],
        "fatigue_model_loaded": state.fatigue_clf.has_trained_model,
        "stress_model_loaded": state.stress_clf.has_trained_model,
    }


def _render_preview_jpeg(
    state: _EngineState,
    frame: CameraFrame,
    *,
    overlay: bool = True,
    mirror: bool = False,
) -> bytes | None:
    try:
        import cv2
        import numpy as np
    except Exception:
        return None

    is_mock = state.camera.is_mock
    if is_mock:
        w, h = 640, 400
        defect = str(frame.metadata.get("defect", "none"))
        bgr = np.zeros((h, w, 3), dtype=np.uint8)
        bgr[:, :] = (24, 15, 10)  # deep clinical slate BGR (#0a0f18)
        if defect == "dark":
            bgr[:, :] = (10, 7, 5)
        # Subtle clinical dot-grid
        grid_color = (34, 24, 18) if defect == "dark" else (52, 37, 26)
        for gx in range(32, w, 32):
            for gy in range(28, h, 28):
                bgr[gy, gx] = grid_color
        if overlay:
            cx = w // 2 + (24 if defect == "high_motion" else 0)
            cy = int(h * 0.49)
            if defect != "no_face":
                silhouette_color = (64, 52, 42) if defect != "dark" else (28, 22, 18)
                tilt = 22.0 if defect == "tilted" else 0.0
                cv2.ellipse(
                    bgr, (cx, cy), (88, 120), tilt, 0, 360, silhouette_color, 1, cv2.LINE_AA
                )
                cv2.ellipse(
                    bgr, (cx, cy + 165), (145, 70), 0, 180, 360, silhouette_color, 1, cv2.LINE_AA
                )
                eye_dx = 34 if not defect == "tilted" else 30
                eye_dy = -16
                if defect == "tilted":
                    cv2.circle(
                        bgr, (cx - eye_dx, cy + eye_dy - 10), 7, (76, 150, 215), 1, cv2.LINE_AA
                    )
                    cv2.circle(
                        bgr, (cx + eye_dx, cy + eye_dy + 10), 7, (76, 150, 215), 1, cv2.LINE_AA
                    )
                else:
                    cv2.circle(bgr, (cx - eye_dx, cy + eye_dy), 7, (195, 165, 55), 1, cv2.LINE_AA)
                    cv2.circle(bgr, (cx + eye_dx, cy + eye_dy), 7, (195, 165, 55), 1, cv2.LINE_AA)
                    cv2.ellipse(
                        bgr, (cx, cy + 44), (24, 9), 0, 0, 180, (195, 165, 55), 1, cv2.LINE_AA
                    )
    else:
        bgr = cv2.cvtColor(frame.frame_rgb, cv2.COLOR_RGB2BGR)
        orig_h, orig_w = bgr.shape[:2]
        preview_max_w = 480 if sys.platform.startswith("linux") else 640
        if orig_w > preview_max_w:
            target_h = int(round(orig_h * (float(preview_max_w) / float(orig_w))))
            bgr = cv2.resize(bgr, (preview_max_w, target_h), interpolation=cv2.INTER_LINEAR)
            sx = float(preview_max_w) / float(orig_w)
            sy = float(target_h) / float(orig_h)
            h, w = target_h, preview_max_w
        else:
            sx, sy = 1.0, 1.0
            h, w = orig_h, orig_w
        if mirror:
            bgr = cv2.flip(bgr, 1)

    if overlay:
        if is_mock:
            sx, sy = 1.0, 1.0

        session = state.active_session
        is_tremor = bool(session is not None and session.stage == AssessmentStage.TREMOR)

        if is_tremor:
            # Stage 5 Hand Tremor HUD: guide brackets, skeletal wireframe, AND all 21 green landmark dots
            hand = state.latest_hand
            hand_ok = bool(hand is not None and hand.hand_detected)
            hud_color = (129, 212, 52) if hand_ok else (60, 178, 251)

            bx1, by1 = int(w * 0.16), int(h * 0.12)
            bx2, by2 = int(w * 0.84), int(h * 0.88)
            tick = 22
            for cx, cy, dy in (
                (bx1, by1, tick),
                (bx2, by1, tick),
                (bx1, by2, -tick),
                (bx2, by2, -tick),
            ):
                dx = tick if cx == bx1 else -tick
                cv2.line(bgr, (cx, cy), (cx + dx, cy), hud_color, 2, cv2.LINE_AA)
                cv2.line(bgr, (cx, cy), (cx, cy + dy), hud_color, 2, cv2.LINE_AA)

            pts: np.ndarray | None = None
            if hand is not None and hand.hand_detected and hand.landmarks_px is not None:
                pts = hand.landmarks_px
            elif is_mock:
                from chiron.camera.hands_tremor import generate_mock_hand_landmarks

                prof = state.sensors.get_profile()
                t_sec = (
                    (utc_now() - session.started_at_utc).total_seconds()
                    if session
                    else (time.time() % 60.0)
                )
                pts = generate_mock_hand_landmarks(prof, t_sec=t_sec, width=w, height=h)

            if pts is not None and len(pts) >= 21:
                # 1. Render skeletal connection lines
                for idx1, idx2 in HAND_CONNECTIONS:
                    if idx1 < len(pts) and idx2 < len(pts):
                        p1x = int(w - pts[idx1][0] * sx) if mirror else int(pts[idx1][0] * sx)
                        p1y = int(pts[idx1][1] * sy)
                        p2x = int(w - pts[idx2][0] * sx) if mirror else int(pts[idx2][0] * sx)
                        p2y = int(pts[idx2][1] * sy)
                        cv2.line(bgr, (p1x, p1y), (p2x, p2y), (145, 224, 34), 2, cv2.LINE_AA)

                # 2. Render the original prominent green landmark dots on ALL 21 hand joints
                for idx, pt in enumerate(pts):
                    hx = int(w - pt[0] * sx) if mirror else int(pt[0] * sx)
                    hy = int(pt[1] * sy)
                    # Solid green dot with darker outline for maximum visibility
                    cv2.circle(bgr, (hx, hy), 4, (34, 224, 145), -1, cv2.LINE_AA)
                    cv2.circle(bgr, (hx, hy), 4, (15, 120, 45), 1, cv2.LINE_AA)

                # 3. Render specialized joint overlays (wrist anchor + fingertip target rings)
                for idx, pt in enumerate(pts):
                    hx = int(w - pt[0] * sx) if mirror else int(pt[0] * sx)
                    hy = int(pt[1] * sy)
                    if idx in (4, 8, 12, 16, 20):  # Fingertips
                        cv2.circle(bgr, (hx, hy), 6, (50, 220, 240), 1, cv2.LINE_AA)
                    elif idx == 0:  # Wrist
                        cv2.circle(bgr, (hx, hy), 7, (240, 180, 50), 2, cv2.LINE_AA)
        else:
            # Face / Alignment mode (Check-in, Consent, C5 Gate, Baseline, Alertness)
            qg = state.latest_gate
            gate_passed = bool(qg and qg.passed)
            face_ok = bool(qg and qg.face_detected)
            ring_color = (
                (145, 224, 34) if gate_passed else ((60, 178, 251) if face_ok else (92, 92, 239))
            )

            center = (w // 2, int(h * 0.48))
            axes = (int(w * 0.21), int(h * 0.34))
            cv2.ellipse(bgr, center, axes, 0, 0, 360, ring_color, 2, cv2.LINE_AA)

            tick = 18
            x1, y1 = int(w * 0.14), int(h * 0.10)
            x2, y2 = int(w * 0.86), int(h * 0.90)
            for cx, cy, dx, dy in (
                (x1, y1, tick, tick),
                (x2, y1, -tick, tick),
                (x1, y2, tick, -tick),
                (x2, y2, -tick, -tick),
            ):
                cv2.line(bgr, (cx, cy), (cx + dx, cy), ring_color, 2, cv2.LINE_AA)
                cv2.line(bgr, (cx, cy), (cx, cy + dy), ring_color, 2, cv2.LINE_AA)

            det = state.latest_face
            if not is_mock and det is not None and det.face_detected and det.landmarks_px is not None:
                pts = det.landmarks_px
                for idx_group, dot_color in (
                    (LEFT_EYE_IDX, (238, 211, 34)),
                    (RIGHT_EYE_IDX, (238, 211, 34)),
                    (MOUTH_OUTER_IDX, (212, 182, 6)),
                ):
                    for idx in idx_group:
                        if idx < len(pts):
                            px = int(w - pts[idx][0] * sx) if mirror else int(pts[idx][0] * sx)
                            py = int(pts[idx][1] * sy)
                            cv2.circle(bgr, (px, py), 2, dot_color, -1, cv2.LINE_AA)
                if len(pts) > 1:
                    nx = int(w - pts[1][0] * sx) if mirror else int(pts[1][0] * sx)
                    ny = int(pts[1][1] * sy)
                    cv2.circle(bgr, (nx, ny), 4, ring_color, -1, cv2.LINE_AA)

    jpeg_quality = 70 if sys.platform.startswith("linux") else 75
    ok, encoded = cv2.imencode(".jpg", bgr, [int(cv2.IMWRITE_JPEG_QUALITY), jpeg_quality])
    if not ok:
        return None
    return bytes(encoded)


def create_app(
    config_dir: Path | str | None = None,
    db_path: Path | str | None = None,
    mode: str | None = None,
    camera_mode: str | None = None,
    sensor_mode: str | None = None,
) -> FastAPI:
    """Construct the FastAPI sidecar app with managed hardware/mock lifecycle."""
    resource_root = resolve_resource_root()
    resolved_db_path = (
        Path(db_path) if db_path is not None else resolve_default_db_path(resource_root)
    )
    is_pytest = bool(os.getenv("PYTEST_CURRENT_TEST"))
    if not is_pytest:
        load_runtime_dotenv([resolved_db_path.parent, resource_root])

    prefs = (
        {}
        if is_pytest
        else _load_runtime_prefs(resolved_db_path.parent / "runtime_prefs.json")
    )
    resolved_config_dir = Path(config_dir) if config_dir is not None else (resource_root / "config")
    explicit_mode = mode or os.getenv("CHIRON_MODE", "").strip() or None

    resolved_sensor_mode = (
        sensor_mode
        or os.getenv("CHIRON_SENSOR_MODE", "").strip()
        or (
            "hardware"
            if explicit_mode == "hardware"
            else str(prefs.get("sensor_mode", "mock") if explicit_mode is None else "mock")
        )
    )
    if resolved_sensor_mode not in ("mock", "hardware"):
        resolved_sensor_mode = "mock"

    resolved_camera_mode = (
        camera_mode
        or os.getenv("CHIRON_CAMERA_MODE", "").strip()
        or (
            "auto"
            if explicit_mode in ("hardware", "hybrid")
            else str(prefs.get("camera_mode", "mock") if explicit_mode != "mock" else "mock")
        )
    )
    if resolved_camera_mode not in ("mock", "opencv", "picamera2", "auto"):
        resolved_camera_mode = "mock"

    resolved_mode = _compute_combined_mode(resolved_sensor_mode, resolved_camera_mode)

    thresholds = load_thresholds_config(resolved_config_dir / "chiron_thresholds.yaml")
    cal_path = resolved_config_dir / "calibration_offsets.json"
    calibration = load_calibration_offsets(cal_path) if cal_path.exists() else None
    pins_path = resolved_config_dir / "hardware_pins.yaml"
    pins_config = load_hardware_pins_config(pins_path) if pins_path.exists() else None
    if pins_config is not None and not is_pytest and isinstance(prefs.get("camera_index"), int):
        pins_config.camera.device_index = int(prefs["camera_index"])

    sensors = SensorSuiteManager(
        mode=resolved_sensor_mode,
        pins_config=pins_config,
        calibration=calibration,
    )
    camera = CameraManager(
        mode=resolved_camera_mode,
        camera_config=pins_config.camera if pins_config else None,
    )
    sync_queue = OfflineSyncQueue(resolved_db_path)
    cloud = FirebaseClient(resolved_db_path)
    if resolved_sensor_mode == "mock":
        cloud.seed_demo_data_if_empty(pull_cloud=False)

    fatigue_clf = FatigueClassifier(resource_root / "models" / "fatigue_model.joblib")
    stress_clf = StressClassifier(resource_root / "models" / "stress_model.joblib")
    event_logger = AssessmentLogger(resolved_db_path.with_name("chiron_events.jsonl"))

    state = _EngineState(
        mode=resolved_mode,
        sensor_mode=resolved_sensor_mode,
        camera_mode=camera.mode,
        thresholds=thresholds,
        sync_queue=sync_queue,
        cloud=cloud,
        sensors=sensors,
        camera=camera,
        fatigue_clf=fatigue_clf,
        stress_clf=stress_clf,
        event_logger=event_logger,
        resource_root=resource_root,
        db_path=resolved_db_path,
        pins_config=pins_config,
        calibration=calibration,
    )

    async def _cancel_runner() -> None:
        if state.runner_task is not None and not state.runner_task.done():
            state.runner_task.cancel()
            try:
                await state.runner_task
            except asyncio.CancelledError:
                pass
        state.runner_task = None

    warmup_task: asyncio.Task[None] | None = None
    cloud_pull_task: asyncio.Task[None] | None = None

    def _schedule_vision_warmup() -> None:
        nonlocal warmup_task
        if state.camera.is_mock or is_pytest:
            return
        if warmup_task is not None and not warmup_task.done():
            return
        state.vision_warming = True
        warmup_task = asyncio.create_task(asyncio.to_thread(warmup_vision_backends, state))

    def _initial_cloud_sync() -> None:
        try:
            if state.cloud.cloud_enabled:
                state.cloud.pull_from_cloud(limit=50)
                if state.sensor_mode == "mock":
                    state.cloud.seed_demo_data_if_empty(pull_cloud=False)
        except Exception as exc:  # noqa: BLE001
            LOGGER.warning("Background initial cloud sync failed: %s", exc)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        nonlocal cloud_pull_task
        try:
            state.sensors.connect_all()
            state.sensor_error = None
        except Exception as exc:  # noqa: BLE001
            state.sensor_error = str(exc)
            LOGGER.warning("Sensor connect failed on startup: %s", exc)
        try:
            with state.camera_lock:
                state.camera.open()
                state.camera_ready = state.camera.health_check()
                state.camera_error = None
        except Exception as exc:  # noqa: BLE001
            state.camera_ready = False
            state.camera_error = str(exc)
            LOGGER.warning("Camera open failed on startup (%s): %s", state.camera.mode, exc)
        _schedule_vision_warmup()
        if state.cloud.cloud_enabled and not is_pytest:
            cloud_pull_task = asyncio.create_task(asyncio.to_thread(_initial_cloud_sync))
        app.state.engine = state
        try:
            yield
        finally:
            if cloud_pull_task is not None and not cloud_pull_task.done():
                cloud_pull_task.cancel()
                try:
                    await cloud_pull_task
                except asyncio.CancelledError:
                    pass
            if warmup_task is not None and not warmup_task.done():
                warmup_task.cancel()
                try:
                    await warmup_task
                except asyncio.CancelledError:
                    pass
            await _cancel_runner()
            with state.vision_lock:
                if state.face_backend is not None:
                    try:
                        state.face_backend.close()
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.warning("Error closing face backend on shutdown: %s", exc)
                    state.face_backend = None
                if state.hand_backend is not None:
                    try:
                        state.hand_backend.close()
                    except Exception as exc:  # noqa: BLE001
                        LOGGER.warning("Error closing hand backend on shutdown: %s", exc)
                    state.hand_backend = None
            with state.camera_lock:
                try:
                    state.camera.close()
                except Exception as exc:  # noqa: BLE001
                    LOGGER.warning("Error closing camera on shutdown: %s", exc)
            try:
                state.sensors.disconnect_all()
            except Exception as exc:  # noqa: BLE001
                LOGGER.warning("Error disconnecting sensors on shutdown: %s", exc)

    app = FastAPI(title="Chiron Screening Engine API", version=__version__, lifespan=lifespan)
    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=r"^(https?://(localhost|127\.0\.0\.1)(:\d+)?|null|file://.*)$",
        allow_methods=["*"],
        allow_headers=["*"],
    )

    dist_dir = resource_root / "desktop" / "dist"

    @app.get("/")
    def get_root(request: Request) -> Any:
        accept = request.headers.get("accept", "")
        if "text/html" in accept and dist_dir.is_dir() and (dist_dir / "index.html").is_file():
            return FileResponse(dist_dir / "index.html")
        return {
            "service": "chiron-sidecar",
            "status": "ok",
            "mode": state.mode,
            "camera_mode": state.camera_mode,
            "sensor_mode": state.sensor_mode,
            "health_endpoint": "/api/v1/health",
            "message": (
                "Chiron local screening API engine is running. "
                "Launch 'Chiron Pre-Op Screening' desktop app for the UI."
            ),
        }

    @app.get("/chiron-icon.png")
    def get_app_icon() -> Any:
        icon_path = dist_dir / "chiron-icon.png"
        if icon_path.is_file():
            return FileResponse(icon_path)
        raise HTTPException(status_code=404)

    @app.get("/api/v1/health")
    def get_health() -> dict:
        return _health_payload(state)

    @app.post("/api/v1/mode")
    async def switch_runtime_mode(req: RuntimeModeRequest) -> dict:
        session = state.active_session
        if session is not None and session.stage in (
            AssessmentStage.QUALITY_GATE,
            AssessmentStage.BASELINE,
            AssessmentStage.TREMOR,
            AssessmentStage.ALERTNESS,
        ):
            raise HTTPException(
                status_code=409,
                detail="Cannot switch camera/sensor mode while screening capture is active",
            )

        target_sensor = req.sensor_mode or state.sensor_mode
        if req.camera_index is not None and state.pins_config is not None:
            state.pins_config.camera.device_index = req.camera_index

        if target_sensor != state.sensor_mode:
            state.sensors.disconnect_all()
            state.sensors = SensorSuiteManager(
                mode=target_sensor,
                pins_config=state.pins_config,
                calibration=state.calibration,
            )
            try:
                state.sensors.connect_all()
                state.sensor_error = None
            except Exception as exc:  # noqa: BLE001
                state.sensor_error = str(exc)
            state.sensor_mode = target_sensor

        def _swap_camera() -> None:
            with state.camera_lock:
                state.camera.close()
                next_cam = CameraManager(
                    mode=req.camera_mode,
                    camera_config=state.pins_config.camera if state.pins_config else None,
                )
                state.camera = next_cam
                state.camera_mode = next_cam.mode
                state.latest_frame = None
                state.latest_face = None
                state.latest_hand = None
                state.latest_gate = None
                try:
                    next_cam.open()
                    state.camera_ready = next_cam.health_check()
                    state.camera_error = None
                except Exception as exc:  # noqa: BLE001
                    state.camera_ready = False
                    state.camera_error = str(exc)

        await asyncio.to_thread(_swap_camera)
        state.mode = _compute_combined_mode(state.sensor_mode, state.camera_mode)
        _schedule_vision_warmup()

        if req.persist and not is_pytest:
            _save_runtime_prefs(
                state.db_path.parent / "runtime_prefs.json",
                {
                    "camera_mode": req.camera_mode,
                    "sensor_mode": state.sensor_mode,
                    "camera_index": state.camera.device_index,
                },
            )
        return _health_payload(state)

    @app.get("/api/v1/cloud/status")
    def get_cloud_status() -> dict:
        diag = state.cloud.diagnostic_status()
        diag["pending_sync_count"] = state.sync_queue.count_pending()
        diag["status"] = "admin_firestore" if state.cloud.cloud_enabled else "offline_mirror"
        diag["db_path"] = str(state.db_path)
        return diag

    @app.post("/api/v1/cloud/connect")
    def reconnect_cloud(req: CloudConnectRequest | None = None) -> dict:
        if req and req.disconnect:
            os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
            os.environ.pop("FIREBASE_PROJECT_ID", None)
            state.cloud.reconnect(project_id="", reinitialize=True)
            diag = state.cloud.diagnostic_status()
            diag["flushed"] = 0
            diag["pulled"] = {"assessments": 0, "alerts": 0, "on_call_roster": 0, "surgeons": 0}
            diag["pending_sync_count"] = state.sync_queue.count_pending()
            diag["status"] = "offline_mirror"
            return diag

        if not is_pytest:
            load_runtime_dotenv([state.db_path.parent, state.resource_root], override=True)
        if req and req.credentials_path:
            cred_file = Path(req.credentials_path).expanduser().resolve()
            if not cred_file.is_file():
                raise HTTPException(
                    status_code=400, detail=f"Credentials file not found: {cred_file}"
                )
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = str(cred_file)
        if req and req.project_id:
            os.environ["FIREBASE_PROJECT_ID"] = req.project_id.strip()

        connected = state.cloud.reconnect(
            project_id=req.project_id if req else None,
            reinitialize=True,
        )
        flushed = 0
        pulled = {"assessments": 0, "alerts": 0, "on_call_roster": 0, "surgeons": 0}
        if connected:
            flushed = state.cloud.flush_sync_queue(state.sync_queue)
            pulled = state.cloud.pull_from_cloud(limit=50)

        diag = state.cloud.diagnostic_status()
        diag["flushed"] = flushed
        diag["pulled"] = pulled
        diag["pending_sync_count"] = state.sync_queue.count_pending()
        diag["status"] = "admin_firestore" if connected else "offline_mirror"
        return diag

    @app.get("/api/v1/camera/frame.jpg")
    async def get_camera_preview_jpeg(overlay: bool = True, mirror: bool = True) -> Response:
        session = state.active_session
        in_capture_stage = session is not None and session.stage in (
            AssessmentStage.QUALITY_GATE,
            AssessmentStage.TREMOR,
            AssessmentStage.ALERTNESS,
        )
        now = utc_now()
        if (
            in_capture_stage
            and state.latest_frame is not None
            and (now - state.latest_frame.timestamp_utc).total_seconds() < 0.25
        ):
            frame = state.latest_frame
        elif (
            state.latest_frame is not None
            and (now - state.latest_frame.timestamp_utc).total_seconds() < 0.075
        ):
            frame = state.latest_frame
        else:
            if not state.camera_ready:
                with state.camera_lock:
                    if state.camera.health_check():
                        state.camera_ready = True
                        state.camera_error = None
                    else:
                        raise HTTPException(
                            status_code=503,
                            detail=state.camera_error or "Camera device is not ready",
                        )
            try:
                frame = await asyncio.to_thread(read_camera_frame_locked, state)
                state.latest_frame = frame
                # Synchronize live face dot detection (~10 Hz with 20ms YuNet) without blocking
                gate_interval_sec = 0.10 if not in_capture_stage else 0.18
                time_since_gate = (now - state.last_gate_eval_utc).total_seconds()
                if not in_capture_stage and time_since_gate >= gate_interval_sec and not state.vision_warming:
                    state.last_gate_eval_utc = now
                    await asyncio.to_thread(
                        evaluate_live_quality_gate,
                        state,
                        frame,
                        update_cache=True,
                        wait_for_lock=False,
                    )
            except Exception as exc:  # noqa: BLE001
                raise HTTPException(status_code=503, detail=str(exc)) from exc

        jpeg_bytes = await asyncio.to_thread(
            _render_preview_jpeg,
            state,
            frame,
            overlay=overlay,
            mirror=mirror,
        )
        if jpeg_bytes is None:
            raise HTTPException(status_code=500, detail="Failed to encode camera preview")
        return Response(
            content=jpeg_bytes,
            media_type="image/jpeg",
            headers={"Cache-Control": "no-store, max-age=0"},
        )

    @app.get("/api/v1/camera/stream.mjpg")
    async def get_camera_stream_mjpeg(
        overlay: bool = True,
        mirror: bool = True,
    ) -> StreamingResponse:
        """Continuous multipart/x-mixed-replace MJPEG stream for zero-latency camera preview."""

        async def frame_generator():
            last_ts = None
            try:
                # If a recent frame is already cached, yield it immediately on connect
                initial_frame = state.latest_frame
                if initial_frame is not None:
                    try:
                        jpeg_bytes = await asyncio.to_thread(
                            _render_preview_jpeg,
                            state,
                            initial_frame,
                            overlay=overlay,
                            mirror=mirror,
                        )
                        if jpeg_bytes is not None:
                            last_ts = initial_frame.timestamp_utc
                            yield (
                                b"--frame\r\n"
                                b"Content-Type: image/jpeg\r\n"
                                b"Content-Length: "
                                + str(len(jpeg_bytes)).encode("ascii")
                                + b"\r\n\r\n"
                                + jpeg_bytes
                                + b"\r\n"
                            )
                    except Exception:
                        pass

                while True:
                    session = state.active_session
                    in_capture_stage = session is not None and session.stage in (
                        AssessmentStage.QUALITY_GATE,
                        AssessmentStage.TREMOR,
                        AssessmentStage.ALERTNESS,
                    )
                    now = utc_now()
                    frame = None
                    if (
                        state.latest_frame is not None
                        and (now - state.latest_frame.timestamp_utc).total_seconds() < 0.075
                    ):
                        frame = state.latest_frame
                    elif (
                        in_capture_stage
                        and state.latest_frame is not None
                        and (now - state.latest_frame.timestamp_utc).total_seconds() < 0.25
                    ):
                        frame = state.latest_frame
                    else:
                        if not state.camera_ready:
                            with state.camera_lock:
                                if state.camera.health_check():
                                    state.camera_ready = True
                                    state.camera_error = None
                                else:
                                    await asyncio.sleep(0.08)
                                    continue
                        try:
                            frame = await asyncio.to_thread(read_camera_frame_locked, state)
                            state.latest_frame = frame
                        except Exception:
                            await asyncio.sleep(0.04)
                            continue

                    if frame is not None and (last_ts is None or frame.timestamp_utc != last_ts):
                        last_ts = frame.timestamp_utc
                        # Keep face tracking dots synchronized at ~10 Hz inside MJPEG stream
                        time_since_gate = (now - state.last_gate_eval_utc).total_seconds()
                        if (
                            not in_capture_stage
                            and not state.vision_warming
                            and time_since_gate >= 0.10
                        ):
                            state.last_gate_eval_utc = now
                            try:
                                await asyncio.to_thread(
                                    evaluate_live_quality_gate,
                                    state,
                                    frame,
                                    update_cache=True,
                                    wait_for_lock=False,
                                )
                            except Exception:
                                pass
                        try:
                            jpeg_bytes = await asyncio.to_thread(
                                _render_preview_jpeg,
                                state,
                                frame,
                                overlay=overlay,
                                mirror=mirror,
                            )
                        except Exception:
                            jpeg_bytes = None
                        if jpeg_bytes is not None:
                            yield (
                                b"--frame\r\n"
                                b"Content-Type: image/jpeg\r\n"
                                b"Content-Length: "
                                + str(len(jpeg_bytes)).encode("ascii")
                                + b"\r\n\r\n"
                                + jpeg_bytes
                                + b"\r\n"
                            )
                    if sys.platform.startswith("linux"):
                        await asyncio.sleep(0.08 if in_capture_stage else 0.14)
                    else:
                        await asyncio.sleep(0.033)
            except (asyncio.CancelledError, GeneratorExit, ConnectionResetError, BrokenPipeError):
                return
            except Exception as exc:  # noqa: BLE001
                LOGGER.debug("Camera stream generator exception: %s", exc)
                return

        return StreamingResponse(
            frame_generator(),
            media_type="multipart/x-mixed-replace; boundary=frame",
            headers={
                "Cache-Control": "no-cache, no-store, must-revalidate",
                "Pragma": "no-cache",
                "Expires": "0",
                "Connection": "keep-alive",
                "X-Accel-Buffering": "no",
            },
        )

    @app.get("/api/v1/config")
    def get_config() -> dict:
        return state.thresholds.model_dump(mode="json")

    @app.get("/api/v1/session/current")
    def get_current_session() -> AssessmentSession | None:
        return state.active_session

    @app.post("/api/v1/session/start")
    async def start_session(req: SessionStartRequest) -> AssessmentSession:
        await _cancel_runner()
        session = AssessmentSession(
            session_id=f"sess-{uuid.uuid4().hex[:12]}",
            surgeon_id=req.surgeon_id,
            stage=AssessmentStage.CONSENT,
            consent_accepted=False,
            started_at_utc=utc_now(),
            elapsed_sec=0.0,
            stage_elapsed_sec=0.0,
            stage_duration_sec=0.0,
            mock_profile=state.sensors.get_profile(),
        )
        state.active_session = session
        state.active_time_scale = req.time_scale
        state.active_auto_advance = req.auto_advance
        state.latest_rppg_hr_bpm = None
        state.latest_perclos_pct = None
        state.latest_hand_detected = None
        state.event_logger.log_assessment_event(
            session.session_id,
            session.stage.value,
            {"surgeon_id": session.surgeon_id, "mode": state.mode},
        )
        return session

    @app.post("/api/v1/session/consent")
    async def submit_consent(req: SessionConsentRequest) -> AssessmentSession:
        session = state.active_session
        if session is None or session.session_id != req.session_id:
            raise HTTPException(status_code=404, detail="Active session not found")
        if not req.accepted:
            raise HTTPException(
                status_code=400,
                detail="Screening requires explicit informed consent before capturing data",
            )
        session.consent_accepted = True
        session.stage = AssessmentStage.QUALITY_GATE
        state.event_logger.log_assessment_event(
            session.session_id,
            session.stage.value,
            {"consent_accepted": True},
        )
        if state.active_auto_advance:
            await _cancel_runner()
            state.runner_task = asyncio.create_task(
                run_screening_session(state, session, time_scale=state.active_time_scale)
            )
        return session

    @app.post("/api/v1/session/abort")
    async def abort_session(req: SessionAbortRequest) -> AssessmentSession:
        session = state.active_session
        if session is None or session.session_id != req.session_id:
            raise HTTPException(status_code=404, detail="Active session not found")
        await _cancel_runner()
        session.stage = AssessmentStage.ABORTED
        state.latest_face_detected = False
        state.latest_hand_detected = False
        state.latest_hand = None
        state.event_logger.log_assessment_event(
            session.session_id,
            session.stage.value,
            {"aborted": True},
        )
        return session

    @app.post("/api/v1/session/reset")
    async def reset_session() -> dict[str, str]:
        await _cancel_runner()
        state.active_session = None
        state.latest_face_detected = False
        state.latest_hand_detected = False
        state.latest_hand = None
        return {"status": "ok", "message": "Session reset to IDLE"}

    @app.post("/api/v1/mock/profile")
    def set_mock_profile(req: MockProfileRequest) -> dict:
        state.sensors.set_profile(req.profile)
        if req.camera_defect is not None:
            state.camera.set_defect(req.camera_defect)
        if state.active_session is not None:
            state.active_session.mock_profile = req.profile
        return {
            "profile": state.sensors.get_profile().value,
            "camera_defect": state.camera.get_defect().value,
        }

    @app.get("/api/v1/assessments")
    def list_assessments(limit: int = 50) -> list[AssessmentResult]:
        return state.cloud.list_assessments(limit=limit)

    @app.get("/api/v1/alerts")
    def list_alerts(limit: int = 50) -> list[AlertRecord]:
        return state.cloud.list_alerts(limit=limit)

    @app.post("/api/v1/alerts/{alert_id}/acknowledge")
    def acknowledge_alert(alert_id: str, req: AcknowledgeAlertRequest) -> dict:
        ok = state.cloud.acknowledge_alert(alert_id, acknowledged_by=req.acknowledged_by)
        if not ok:
            raise HTTPException(status_code=404, detail="Alert not found")
        return {"acknowledged": True, "alert_id": alert_id}

    @app.get("/api/v1/roster")
    def list_roster() -> list[RosterEntry]:
        return state.cloud.list_roster()

    @app.post("/api/v1/roster")
    def upsert_roster(entry: RosterEntry) -> RosterEntry:
        state.cloud.upsert_roster_entry(entry)
        return entry

    @app.delete("/api/v1/roster/{roster_id}")
    def delete_roster(roster_id: str) -> dict:
        deleted = state.cloud.delete_roster_entry(roster_id)
        if not deleted:
            raise HTTPException(status_code=404, detail="Roster entry not found")
        return {"deleted": True, "roster_id": roster_id}

    @app.get("/api/v1/surgeons")
    def list_surgeons() -> list[SurgeonProfile]:
        return state.cloud.list_surgeons()

    @app.post("/api/v1/sync/flush")
    def flush_sync_queue(force: bool = True) -> dict:
        flushed = state.cloud.flush_sync_queue(state.sync_queue, force=force)
        pulled = state.cloud.pull_from_cloud(limit=50) if state.cloud.cloud_enabled else {
            "assessments": 0,
            "alerts": 0,
            "on_call_roster": 0,
            "surgeons": 0,
        }
        return {
            "flushed": flushed,
            "pulled": pulled,
            "pending_sync_count": state.sync_queue.count_pending(),
            "cloud_enabled": state.cloud.cloud_enabled,
            "cloud_error": state.cloud.last_error,
        }

    @app.get("/api/v1/models/analytics")
    def get_model_analytics() -> dict[str, Any]:
        """Return comprehensive validation analytics, metrics, and figures for both ML engines."""
        return {
            "fatigue_model": {
                "name": "UTA-RLDD Facial Fatigue Classifier",
                "loaded": state.fatigue_clf.has_trained_model,
                "architecture": (
                    "Soft-Voting Ensemble (RandomForest + ExtraTrees + HistGradientBoosting)"
                ),
                "dataset": "UTA-RLDD (40 subjects, 1,210 windows)",
                "cv_strategy": "5-Fold StratifiedGroupKFold (Subject-Independent)",
                "metrics": {
                    "accuracy": 0.8463,
                    "recall": 0.8694,
                    "precision": 0.8310,
                    "f1": 0.8498,
                    "fnr": 0.1306,
                    "specificity": 0.8231,
                },
                "folds": [
                    {"fold": "Fold 1", "accuracy": 0.791, "f1": 0.798},
                    {"fold": "Fold 2", "accuracy": 0.833, "f1": 0.839},
                    {"fold": "Fold 3", "accuracy": 0.873, "f1": 0.877},
                    {"fold": "Fold 4", "accuracy": 0.842, "f1": 0.846},
                    {"fold": "Fold 5", "accuracy": 0.839, "f1": 0.844},
                    {"fold": "Mean CV", "accuracy": 0.8356, "f1": 0.8408},
                ],
                "features": [
                    {
                        "name": "PERCLOS (% Time Eyes Closed)",
                        "importance": 0.4360,
                        "category": "C1 Eye Closure",
                    },
                    {
                        "name": "Eye Aspect Ratio (EAR)",
                        "importance": 0.2157,
                        "category": "C1 Eye Opening",
                    },
                    {
                        "name": "Blink Rate (bpm)",
                        "importance": 0.1277,
                        "category": "C1 Dynamic",
                    },
                    {
                        "name": "Head Pitch Droop (deg)",
                        "importance": 0.0842,
                        "category": "C3 Cervical Posture",
                    },
                    {
                        "name": "Chin-to-Nose Spacing",
                        "importance": 0.0735,
                        "category": "C3 Facial Sag",
                    },
                    {
                        "name": "Mouth Aspect Ratio (MAR)",
                        "importance": 0.0563,
                        "category": "C2 Yawn Aperture",
                    },
                    {
                        "name": "Yawn Count",
                        "importance": 0.0066,
                        "category": "C2 Sustained Episodes",
                    },
                ],
            },
            "stress_model": {
                "name": "WESAD Multimodal Stress Classifier",
                "loaded": state.stress_clf.has_trained_model,
                "architecture": "Balanced Random Forest (100 Trees)",
                "dataset": "WESAD Chest ECG + Wrist Multimodal (15 subjects, 2,151 windows)",
                "cv_strategy": "Leave-One-Subject-Out (LOSO 15 Subjects)",
                "metrics": {
                    "accuracy": 0.8642,
                    "macro_f1": 0.8419,
                    "macro_recall": 0.8502,
                    "macro_precision": 0.8351,
                    "fnr": 0.1848,
                    "specificity": 0.8852,
                    "three_class_accuracy": 0.8461,
                    "three_class_macro_f1": 0.8285,
                },
                "modalities": [
                    {
                        "modality": "Cardiac ECG (AD8232)",
                        "weight": 0.385,
                        "biomarkers": "HR mean, RMS amplitude, pNN50, RMSSD",
                    },
                    {
                        "modality": "Electrodermal Activity (EDA/GSR)",
                        "weight": 0.292,
                        "biomarkers": "Tonic SCL, phasic SCR amplitude, peak frequency",
                    },
                    {
                        "modality": "Optical BVP/rPPG (MAX30102)",
                        "weight": 0.164,
                        "biomarkers": "Optical HR est, pulse SDNN",
                    },
                    {
                        "modality": "Skin Temperature (MAX30205)",
                        "weight": 0.098,
                        "biomarkers": "Mean skin temp, thermal cooling slope",
                    },
                    {
                        "modality": "Accelerometer (MPU6050)",
                        "weight": 0.061,
                        "biomarkers": "Micro-tremor std, static gravity norm",
                    },
                ],
                "loso_subjects": [
                    {"subject_id": "S2", "accuracy": 0.854},
                    {"subject_id": "S3", "accuracy": 0.957},
                    {"subject_id": "S4", "accuracy": 0.823},
                    {"subject_id": "S5", "accuracy": 0.799},
                    {"subject_id": "S6", "accuracy": 0.951},
                    {"subject_id": "S7", "accuracy": 0.972},
                    {"subject_id": "S8", "accuracy": 0.958},
                    {"subject_id": "S9", "accuracy": 0.853},
                    {"subject_id": "S10", "accuracy": 0.584},
                    {"subject_id": "S11", "accuracy": 0.965},
                    {"subject_id": "S13", "accuracy": 0.986},
                    {"subject_id": "S14", "accuracy": 0.697},
                    {"subject_id": "S15", "accuracy": 0.779},
                    {"subject_id": "S16", "accuracy": 0.895},
                    {"subject_id": "S17", "accuracy": 0.899},
                ],
            },
            "figures": [
                {
                    "id": "model_executive_dashboard",
                    "title": "Dual-Model Performance & Clinical Bounds",
                    "url": "/api/v1/models/figures/model_executive_dashboard.png",
                },
                {
                    "id": "fatigue_confusion_matrix",
                    "title": "UTA-RLDD Fatigue Confusion Matrix",
                    "url": "/api/v1/models/figures/fatigue_confusion_matrix.png",
                },
                {
                    "id": "fatigue_cv_folds",
                    "title": "5-Fold Subject-Independent CV on UTA-RLDD",
                    "url": "/api/v1/models/figures/fatigue_cv_folds.png",
                },
                {
                    "id": "fatigue_metric_comparison",
                    "title": "Baseline vs Boosted Ensemble Performance",
                    "url": "/api/v1/models/figures/fatigue_metric_comparison.png",
                },
                {
                    "id": "fatigue_feature_importance",
                    "title": "Facial Geometric Feature Importance",
                    "url": "/api/v1/models/figures/fatigue_feature_importance.png",
                },
                {
                    "id": "fatigue_roc_pr_curves",
                    "title": "Fatigue Discrimination ROC & PR Curves",
                    "url": "/api/v1/models/figures/fatigue_roc_pr_curves.png",
                },
                {
                    "id": "stress_confusion_matrix_3class",
                    "title": "WESAD 3-Class Confusion Matrix (Baseline vs Stress vs Amusement)",
                    "url": "/api/v1/models/figures/stress_confusion_matrix_3class.png",
                },
                {
                    "id": "stress_confusion_matrix",
                    "title": "WESAD Clinical Binary Triage Matrix",
                    "url": "/api/v1/models/figures/stress_confusion_matrix.png",
                },
                {
                    "id": "stress_loso_distribution",
                    "title": "15-Subject LOSO Generalization",
                    "url": "/api/v1/models/figures/stress_loso_distribution.png",
                },
                {
                    "id": "stress_modality_contributions",
                    "title": "Multimodal 5-Sensor Biomarker Breakdown",
                    "url": "/api/v1/models/figures/stress_modality_contributions.png",
                },
                {
                    "id": "stress_roc_pr_curves",
                    "title": "Stress Discrimination ROC & PR Curves",
                    "url": "/api/v1/models/figures/stress_roc_pr_curves.png",
                },
            ],
            "reports": [
                {
                    "name": "Comprehensive Model Analytics & Benchmarks",
                    "path": "docs/reports/model_analytics_and_benchmarks.md",
                },
                {
                    "name": "Interactive Browser Analytics Dashboard",
                    "path": "docs/reports/model_analytics_dashboard.html",
                },
                {
                    "name": "UTA-RLDD Fatigue Evaluation Report",
                    "path": "docs/reports/fatigue_model_report.md",
                },
                {
                    "name": "WESAD Multimodal Stress Evaluation Report",
                    "path": "docs/reports/stress_model_report.md",
                },
                {
                    "name": "Fatigue 5-Fold Cross-Validation CSV",
                    "path": "docs/reports/fatigue_model_cv_folds.csv",
                },
                {
                    "name": "Stress 15-Subject LOSO Accuracy CSV",
                    "path": "docs/reports/stress_model_loso_subjects.csv",
                },
                {
                    "name": "Full Model Benchmarks JSON Summary",
                    "path": "docs/reports/model_benchmarks_summary.json",
                },
            ],
        }

    @app.get("/api/v1/models/figures/{figure_name}")
    def get_model_figure(figure_name: str) -> FileResponse:
        """Serve generated clinical visualization figures."""
        safe_name = Path(figure_name).name
        root_dir = Path(__file__).resolve().parents[3]
        candidates = [
            resource_root / "docs" / "reports" / "figures" / safe_name,
            resource_root / "figures" / safe_name,
            resource_root / "public" / "figures" / safe_name,
            root_dir / "docs" / "reports" / "figures" / safe_name,
            root_dir / "desktop" / "public" / "figures" / safe_name,
            root_dir / "desktop" / "dist" / "figures" / safe_name,
        ]
        fig_path = next((p for p in candidates if p.is_file()), None)
        if fig_path is None:
            raise HTTPException(status_code=404, detail="Figure not found")
        media_type = "image/svg+xml" if safe_name.endswith(".svg") else "image/png"
        return FileResponse(fig_path, media_type=media_type)

    def _read_ws_sensors() -> tuple[Any, dict[str, float]]:
        with state.sensor_lock:
            try:
                vitals = state.sensors.read_vitals()
                state.sensor_error = None
            except Exception as exc:  # noqa: BLE001
                state.sensor_error = str(exc)
                vitals = VitalsReading()  # nothing measured
            try:
                read_imu_fn = getattr(state.sensors, "read_imu_sample", None)
                if callable(read_imu_fn):
                    imu_sample = read_imu_fn()
                else:
                    imu_driver = state.sensors.drivers.get(SensorType.MPU6050)
                    imu_sample = (
                        imu_driver.read_sample().values if imu_driver is not None else {}
                    )
            except Exception:
                imu_sample = {}
        return vitals, imu_sample

    def _imu_axes(sample: dict[str, float], *keys: str) -> tuple[float, float, float] | None:
        vals = [_finite_or_none(sample.get(key)) for key in keys]
        return None if None in vals else (vals[0], vals[1], vals[2])  # type: ignore[return-value]

    def _finite_or_none(v: Any) -> float | None:
        if v is None:
            return None
        try:
            f = float(v)
            return round(f, 4) if math.isfinite(f) else None
        except (TypeError, ValueError):
            return None

    @app.websocket("/ws/telemetry")
    async def telemetry_stream(websocket: WebSocket) -> None:
        await websocket.accept()
        try:
            while True:
                vitals, imu_sample = await asyncio.to_thread(_read_ws_sensors)

                session = state.active_session
                in_capture_stage = session is not None and session.stage in (
                    AssessmentStage.QUALITY_GATE,
                    AssessmentStage.TREMOR,
                    AssessmentStage.ALERTNESS,
                )

                qg: QualityGateStatus
                if session is not None and session.stage == AssessmentStage.TREMOR:
                    qg = QualityGateStatus(
                        passed=bool(state.latest_hand_detected),
                        face_detected=False,
                        luma=float(state.latest_frame.luma_mean) if state.latest_frame else 128.0,
                        yaw_deg=0.0,
                        pitch_deg=0.0,
                        roll_deg=0.0,
                        motion_px=0.0,
                        guidance_messages=(
                            []
                            if state.latest_hand_detected
                            else ["Hold dominant hand steady in view of camera"]
                        ),
                    )
                else:
                    gate_fresh_ttl = 0.35 if not in_capture_stage else 0.8
                    is_gate_fresh = (
                        state.latest_gate is not None
                        and state.latest_frame is not None
                        and (utc_now() - state.latest_frame.timestamp_utc).total_seconds() < gate_fresh_ttl
                    )
                    if in_capture_stage and state.latest_gate is not None:
                        qg = state.latest_gate
                    elif is_gate_fresh:
                        qg = state.latest_gate  # type: ignore[assignment]
                    elif not state.camera_ready:
                        qg = QualityGateStatus(
                            passed=False,
                            face_detected=False,
                            luma=0.0,
                            yaw_deg=0.0,
                            pitch_deg=0.0,
                            roll_deg=0.0,
                            motion_px=0.0,
                            guidance_messages=[
                                state.camera_error
                                or "Camera offline; reconnect or switch to Simulator."
                            ],
                        )
                    else:
                        try:
                            cam_frame = await asyncio.to_thread(read_camera_frame_locked, state)
                            state.latest_frame = cam_frame
                            qg = await asyncio.to_thread(
                                evaluate_live_quality_gate,
                                state,
                                cam_frame,
                                update_cache=True,
                                wait_for_lock=False,
                            )
                        except Exception as exc:  # noqa: BLE001
                            qg = QualityGateStatus(
                                passed=False,
                                face_detected=False,
                                luma=0.0,
                                yaw_deg=0.0,
                                pitch_deg=0.0,
                                roll_deg=0.0,
                                motion_px=0.0,
                                guidance_messages=[str(exc)],
                            )

                frame = TelemetryFrame(
                    session_id=session.session_id if session else None,
                    stage=session.stage if session else AssessmentStage.IDLE,
                    session_elapsed_sec=session.elapsed_sec if session else 0.0,
                    stage_elapsed_sec=session.stage_elapsed_sec if session else 0.0,
                    stage_duration_sec=session.stage_duration_sec if session else 0.0,
                    vitals=vitals,
                    gyro_dps=_imu_axes(imu_sample, "gx_dps", "gy_dps", "gz_dps"),
                    accel_g=_imu_axes(imu_sample, "ax_g", "ay_g", "az_g"),
                    leads_status="disconnected" if vitals.ecg_mv is None else "connected",
                    quality_gate=qg,
                    mock_profile=state.sensors.get_profile(),
                    ear=_finite_or_none(state.latest_ear),
                    mar=_finite_or_none(state.latest_mar),
                    perclos_pct=_finite_or_none(state.latest_perclos_pct),
                    head_pitch_deg=_finite_or_none(state.latest_head_pitch_deg),
                    hand_detected=state.latest_hand_detected,
                    rppg_hr_bpm=_finite_or_none(state.latest_rppg_hr_bpm),
                    camera_mode=state.camera_mode,
                    camera_ready=state.camera_ready,
                    sensor_mode=state.sensor_mode,
                    timestamp_utc=utc_now(),
                )
                await websocket.send_json(frame.model_dump(mode="json"))
                await asyncio.sleep(0.5)
        except (WebSocketDisconnect, asyncio.CancelledError):
            return
        except Exception as exc:  # noqa: BLE001
            LOGGER.debug("Telemetry websocket disconnected: %s", exc)
            return

    if dist_dir.is_dir():
        from fastapi.staticfiles import StaticFiles

        if (dist_dir / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="static_assets")
        if (dist_dir / "figures").is_dir():
            app.mount("/figures", StaticFiles(directory=str(dist_dir / "figures")), name="static_figures")
        app.mount("/kiosk", StaticFiles(directory=str(dist_dir), html=True), name="kiosk_ui")

    return app
