"""Live OpenCV + MediaPipe (FaceLandmarker & HandLandmarker) webcam probe."""

from __future__ import annotations

import argparse
import sys
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from chiron.camera.face_metrics import MediaPipeFaceMeshBackend
from chiron.camera.hands_tremor import MediaPipeHandsBackend
from chiron.camera.opencv_camera import CameraIOError, OpenCVCamera
from chiron.camera.quality_gate import evaluate_quality_gate
from chiron.core.config_loader import QualityGateConfig, load_thresholds_config
from chiron.core.paths import resolve_resource_root


def probe_live_camera(
    camera_index: int = 0,
    duration_sec: float = 2.0,
    *,
    camera_factory: Callable[[int], Any] | None = None,
    face_backend: Any | None = None,
    hand_backend: Any | None = None,
    quality_config: QualityGateConfig | None = None,
) -> dict[str, Any]:
    """Open webcam, capture frames, and run MediaPipe Face & Hand + C5 quality checks."""
    repo_root = resolve_resource_root()
    q_cfg = quality_config or load_thresholds_config(
        repo_root / "config" / "chiron_thresholds.yaml"
    ).quality_gate
    cam = (
        camera_factory(camera_index)
        if camera_factory is not None
        else OpenCVCamera(device_index=camera_index, width=640, height=480, fps=30)
    )
    face = face_backend if face_backend is not None else MediaPipeFaceMeshBackend()
    hand = hand_backend if hand_backend is not None else MediaPipeHandsBackend()

    summary: dict[str, Any] = {
        "camera_index": int(camera_index),
        "camera_opened": False,
        "frame_count": 0,
        "resolution": "0x0",
        "mean_luma": 0.0,
        "measured_fps": 0.0,
        "face_frames_detected": 0,
        "hand_frames_detected": 0,
        "quality_gate_passed_frames": 0,
        "last_guidance": [],
        "error": None,
    }

    lumas: list[float] = []
    try:
        cam.open()
        summary["camera_opened"] = True
        loop_start_t: float | None = None
        deadline = time.monotonic() + max(0.05, float(duration_sec))
        prev_frame = None
        prev_center: tuple[float, float] | None = None

        while summary["frame_count"] < 2 or time.monotonic() < deadline:
            frame = cam.read_frame()
            summary["frame_count"] += 1
            h, w = int(frame.frame_rgb.shape[0]), int(frame.frame_rgb.shape[1])
            summary["resolution"] = f"{w}x{h}"
            lumas.append(float(frame.luma_mean))

            face_res = face.detect(frame.frame_rgb)
            if face_res.face_detected:
                summary["face_frames_detected"] += 1

            hand_res = hand.detect(frame.frame_rgb)
            if hand_res.hand_detected:
                summary["hand_frames_detected"] += 1

            # Start capture timer after Frame 1 so lazy TFLite load is not billed to FPS
            if loop_start_t is None:
                loop_start_t = time.monotonic()
                deadline = loop_start_t + max(0.05, float(duration_sec))

            gate = evaluate_quality_gate(
                frame,
                q_cfg,
                detection=face_res,
                prev_frame=prev_frame,
                prev_center_px=prev_center,
            )
            if gate.passed:
                summary["quality_gate_passed_frames"] += 1
            summary["last_guidance"] = list(gate.guidance_messages)

            prev_frame = frame
            prev_center = face_res.face_center_px if face_res.face_detected else None
            if time.monotonic() >= deadline and summary["frame_count"] >= 2:
                break
            time.sleep(0.01)

        steady_frames = max(1, summary["frame_count"] - 1)
        elapsed = max(1e-3, time.monotonic() - (loop_start_t or time.monotonic()))
        summary["mean_luma"] = round(float(np.mean(lumas)), 2) if lumas else 0.0
        summary["measured_fps"] = round(steady_frames / elapsed, 2)
    except (CameraIOError, RuntimeError, OSError) as exc:
        summary["error"] = str(exc)
    finally:
        for res in (cam, face, hand):
            close_fn = getattr(res, "close", None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass
    return summary


def build_arg_parser() -> argparse.ArgumentParser:
    """Create CLI parser for live camera & MediaPipe verification."""
    parser = argparse.ArgumentParser(
        description="Verify physical OpenCV webcam and MediaPipe Tasks models."
    )
    parser.add_argument("--camera-index", type=int, default=0)
    parser.add_argument("--duration-sec", type=float, default=2.5)
    return parser


def main(argv: list[str] | None = None) -> int:
    """Run live webcam probe and print formatted diagnostic summary."""
    args = build_arg_parser().parse_args(argv)
    res = probe_live_camera(camera_index=args.camera_index, duration_sec=args.duration_sec)
    print("=== CHIRON LIVE CAMERA + MEDIAPIPE PROBE ===")
    for key, val in res.items():
        print(f"{key}: {val}")
    return 0 if res["camera_opened"] and res["frame_count"] >= 1 and res["error"] is None else 2


if __name__ == "__main__":
    sys.exit(main())
