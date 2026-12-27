from pathlib import Path

import numpy as np
import pytest

from chiron.core.config_loader import load_calibration_offsets
from chiron.sensors.calibration import (
    calibrate_gyro_accel_bias,
    calibrate_scalar_offsets,
    run_calibration_session,
)


def test_calibrate_scalar_offsets_math():
    measured = [74.0, 76.0, 75.0]
    reference = [72.0, 72.0, 72.0]
    summary = calibrate_scalar_offsets(measured, reference)
    assert summary["offset"] == pytest.approx(-3.0)
    assert summary["mae_before"] == pytest.approx(3.0)
    assert summary["mae_after"] < summary["mae_before"]


def test_calibrate_gyro_accel_bias_removes_stationary_drift():
    gyro = np.tile([0.5, -0.3, 0.2], (20, 1))
    accel = np.tile([0.04, -0.02, 1.03], (20, 1))
    gyro_bias, accel_bias = calibrate_gyro_accel_bias(gyro, accel)
    assert gyro_bias == pytest.approx([0.5, -0.3, 0.2], abs=1e-6)
    assert accel_bias == pytest.approx([0.04, -0.02, 0.03], abs=1e-6)


def test_run_calibration_session_writes_offsets_and_report(tmp_path: Path):
    out_json = tmp_path / "calibration_offsets.json"
    out_report = tmp_path / "sensor_calibration_report.md"

    report = run_calibration_session(
        mode="mock",
        reference_device="Fluke ProSim 8",
        ref_hr_bpm=72.0,
        ref_spo2_pct=98.0,
        ref_skin_temp_c=36.6,
        ref_ecg_mv=0.0,
        sample_count=5,
        output_config_path=out_json,
        report_path=out_report,
    )

    assert out_json.exists()
    assert out_report.exists()
    loaded = load_calibration_offsets(out_json)
    assert loaded.reference_device == "Fluke ProSim 8"
    assert report.reference_device == "Fluke ProSim 8"
    assert "Fluke ProSim 8" in out_report.read_text(encoding="utf-8")
