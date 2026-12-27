"""Per-sensor calibration against a reference device and Markdown report generator."""

from __future__ import annotations

import sys
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

import numpy as np
from pydantic import BaseModel

from chiron.core.config_loader import (
    CalibrationOffsets,
    HardwarePinsConfig,
    OffsetValues,
    save_calibration_offsets,
)
from chiron.core.logging_utils import AssessmentLogger
from chiron.core.paths import resolve_default_db_path, resolve_resource_root
from chiron.core.schemas import SensorType, utc_now
from chiron.sensors.manager import SensorSuiteManager


class CalibrationReport(BaseModel):
    """Structured outcome of a multi-sensor reference calibration run."""

    reference_device: str
    calibrated_at_utc: datetime
    sample_count: int
    mode: str
    offsets: CalibrationOffsets
    metrics: dict[str, dict[str, float]]


def calibrate_scalar_offsets(
    measured: Sequence[float],
    reference: Sequence[float],
) -> dict[str, float]:
    """Compute additive offset `mean(reference - measured)` and before/after MAE."""
    measured_arr = np.asarray(measured, dtype=np.float64)
    reference_arr = np.asarray(reference, dtype=np.float64)
    if measured_arr.ndim != 1 or reference_arr.ndim != 1:
        raise ValueError("measured and reference must be 1D sequences")
    if len(measured_arr) == 0 or len(measured_arr) != len(reference_arr):
        raise ValueError("measured and reference must be non-empty and of equal length")

    mae_before = float(np.mean(np.abs(measured_arr - reference_arr)))
    offset = float(np.mean(reference_arr - measured_arr))
    mae_after = float(np.mean(np.abs((measured_arr + offset) - reference_arr)))
    return {
        "offset": round(offset, 6),
        "mae_before": round(mae_before, 6),
        "mae_after": round(mae_after, 6),
        "mean_measured": round(float(np.mean(measured_arr)), 6),
        "mean_reference": round(float(np.mean(reference_arr)), 6),
    }


def calibrate_gyro_accel_bias(
    gyro_samples: np.ndarray,
    accel_samples: np.ndarray,
) -> tuple[list[float], list[float]]:
    """Estimate stationary MPU6050 gyro zero-rate drift and accel bias around [0, 0, +1g]."""
    gyro = np.asarray(gyro_samples, dtype=np.float64)
    accel = np.asarray(accel_samples, dtype=np.float64)
    if gyro.ndim != 2 or gyro.shape[1] != 3 or len(gyro) == 0:
        raise ValueError("gyro_samples must have shape (N, 3) with N >= 1")
    if accel.ndim != 2 or accel.shape[1] != 3 or len(accel) == 0:
        raise ValueError("accel_samples must have shape (N, 3) with N >= 1")

    gyro_bias = np.mean(gyro, axis=0)
    gravity_target = np.array([0.0, 0.0, 1.0], dtype=np.float64)
    accel_bias = np.mean(accel, axis=0) - gravity_target
    return (
        [round(float(v), 6) for v in gyro_bias],
        [round(float(v), 6) for v in accel_bias],
    )


def _render_markdown_report(report: CalibrationReport) -> str:
    off = report.offsets.offsets
    lines = [
        "# Chiron Sensor Calibration Report",
        "",
        f"- **Calibrated At (UTC):** {report.calibrated_at_utc.isoformat()}",
        f"- **Reference Device:** {report.reference_device}",
        f"- **Acquisition Mode:** `{report.mode}`",
        f"- **Samples Per Channel:** {report.sample_count}",
        "",
        "## Scalar Channel Offsets",
        "",
        "| Channel | Unit | Mean Measured | Reference | Additive Offset | MAE Before | MAE After |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: |",
    ]
    unit_map = {
        "hr_bpm": "bpm",
        "spo2_pct": "%",
        "skin_temp_c": "C",
        "ecg_mv": "mV",
    }
    for key in ("hr_bpm", "spo2_pct", "skin_temp_c", "ecg_mv"):
        m = report.metrics[key]
        lines.append(
            f"| `{key}` | {unit_map[key]} | {m['mean_measured']:.4f} | "
            f"{m['mean_reference']:.4f} | {m['offset']:+.4f} | "
            f"{m['mae_before']:.4f} | {m['mae_after']:.4f} |"
        )

    lines.extend(
        [
            "",
            "## Stationary IMU Bias Vectors (Subtracted on Read)",
            "",
            f"- **MPU6050 Gyro Bias (deg/s):** `{off.gyro_bias_dps}`",
            f"- **MPU6050 Accel Bias (g, relative to [0, 0, +1.0]g):** `{off.accel_bias_g}`",
            "",
            "## Verification Rule",
            "",
            "Additive offsets satisfy `calibrated = raw + offset` for MAX30102, "
            "ADS1115+AD8232 ECG, and MAX30205, and `calibrated = raw - bias` for MPU6050.",
            "",
        ]
    )
    return "\n".join(lines)


def run_calibration_session(
    *,
    mode: str = "mock",
    reference_device: str = "Reference PulseOx",
    ref_hr_bpm: float = 72.0,
    ref_spo2_pct: float = 98.0,
    ref_skin_temp_c: float = 36.5,
    ref_ecg_mv: float = 0.0,
    sample_count: int = 10,
    output_config_path: Path | None = None,
    report_path: Path | None = None,
    pins_config: HardwarePinsConfig | None = None,
    event_logger: AssessmentLogger | None = None,
    save_to_disk: bool = True,
) -> CalibrationReport:
    """Acquire raw samples, fit offsets against references, and save JSON + report."""
    if sample_count < 1:
        raise ValueError("sample_count must be >= 1")

    repo_root = resolve_resource_root()
    writable_root = (
        resolve_default_db_path(repo_root).parent if getattr(sys, "frozen", False) else repo_root
    )
    resolved_output_path = output_config_path or (
        writable_root / "config" / "calibration_offsets.json"
    )
    resolved_report_path = report_path or (
        writable_root / "docs" / "reports" / "sensor_calibration_report.md"
    )

    manager = SensorSuiteManager(
        mode=mode,
        pins_config=pins_config,
        calibration=CalibrationOffsets(),
        seed=42 if mode == "mock" else None,
    )
    manager.connect_all()
    try:
        hr_vals: list[float] = []
        spo2_vals: list[float] = []
        temp_vals: list[float] = []
        ecg_vals: list[float] = []
        gyro_rows: list[list[float]] = []
        accel_rows: list[list[float]] = []

        mpu_driver = manager.drivers[SensorType.MPU6050]
        for _ in range(sample_count):
            vitals = manager.read_vitals()
            hr_vals.append(vitals.hr_bpm)
            spo2_vals.append(vitals.spo2_pct)
            temp_vals.append(vitals.skin_temp_c)
            ecg_vals.append(vitals.ecg_mv)

            imu = mpu_driver.read_sample().values
            gyro_rows.append([imu["gx_dps"], imu["gy_dps"], imu["gz_dps"]])
            accel_rows.append([imu["ax_g"], imu["ay_g"], imu["az_g"]])
    finally:
        manager.disconnect_all()

    for label, channel in (
        ("heart rate", hr_vals),
        ("SpO2", spo2_vals),
        ("skin temperature", temp_vals),
        ("ECG", ecg_vals),
    ):
        if any(v is None for v in channel):
            raise ValueError(
                f"Cannot calibrate {label}: the sensor had no valid signal for every sample. "
                "Attach all sensors, wait 10 seconds, and try again."
            )

    hr_summary = calibrate_scalar_offsets(hr_vals, [ref_hr_bpm] * sample_count)
    spo2_summary = calibrate_scalar_offsets(spo2_vals, [ref_spo2_pct] * sample_count)
    temp_summary = calibrate_scalar_offsets(temp_vals, [ref_skin_temp_c] * sample_count)
    ecg_summary = calibrate_scalar_offsets(ecg_vals, [ref_ecg_mv] * sample_count)
    gyro_bias, accel_bias = calibrate_gyro_accel_bias(
        np.asarray(gyro_rows, dtype=np.float64),
        np.asarray(accel_rows, dtype=np.float64),
    )

    timestamp = utc_now()
    offsets = CalibrationOffsets(
        schema_version="1.0",
        calibrated_at_utc=timestamp,
        reference_device=reference_device,
        offsets=OffsetValues(
            hr_bpm_offset=hr_summary["offset"],
            spo2_pct_offset=spo2_summary["offset"],
            skin_temp_c_offset=temp_summary["offset"],
            ecg_mv_offset=ecg_summary["offset"],
            gyro_bias_dps=gyro_bias,
            accel_bias_g=accel_bias,
        ),
    )
    if save_to_disk:
        save_calibration_offsets(offsets, resolved_output_path)

    report = CalibrationReport(
        reference_device=reference_device,
        calibrated_at_utc=timestamp,
        sample_count=sample_count,
        mode=mode,
        offsets=offsets,
        metrics={
            "hr_bpm": hr_summary,
            "spo2_pct": spo2_summary,
            "skin_temp_c": temp_summary,
            "ecg_mv": ecg_summary,
        },
    )
    if save_to_disk:
        resolved_report_path.parent.mkdir(parents=True, exist_ok=True)
        resolved_report_path.write_text(_render_markdown_report(report), encoding="utf-8")

    if event_logger is not None:
        event_logger.log_calibration_event(
            reference_device=reference_device,
            offsets=offsets.offsets.model_dump(mode="json"),
        )

    return report
