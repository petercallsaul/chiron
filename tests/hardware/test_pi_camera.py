from pathlib import Path

import pytest

from chiron.camera.face_metrics import FaceAlertnessPipeline
from chiron.camera.manager import CameraManager
from chiron.core.config_loader import load_hardware_pins_config, load_thresholds_config


@pytest.mark.hardware
def test_physical_camera_captures_and_runs_quality_gate():
    """Hardware-only test capturing one live frame on Windows webcam or Raspberry Pi camera."""
    repo_root = Path(__file__).resolve().parents[2]
    pins = load_hardware_pins_config(repo_root / "config" / "hardware_pins.yaml")
    thresholds = load_thresholds_config(repo_root / "config" / "chiron_thresholds.yaml")

    mgr = CameraManager(mode="auto", camera_config=pins.camera)
    pipeline = FaceAlertnessPipeline(thresholds)
    try:
        mgr.open()
    except Exception as exc:
        pipeline.close()
        pytest.skip(f"Physical camera device not reachable: {exc}")
    try:
        frame = mgr.read_frame()
        assert frame.frame_rgb.ndim == 3
        qg, _ = pipeline.process_frame(frame)
        assert isinstance(qg.luma, float)
    finally:
        pipeline.close()
        mgr.close()
