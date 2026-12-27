from pathlib import Path

import pytest

from chiron.core.config_loader import (
    CalibrationOffsets,
    ConfigError,
    load_calibration_offsets,
    load_hardware_pins_config,
    load_thresholds_config,
    save_calibration_offsets,
)


def test_load_default_configs(
    thresholds_path: Path,
    hardware_pins_path: Path,
    calibration_offsets_path: Path,
):
    thresholds = load_thresholds_config(thresholds_path)
    assert thresholds.assessment.max_duration_sec == 90
    assert thresholds.rppg.enabled is False
    total_weight = (
        thresholds.fusion.weights.fatigue
        + thresholds.fusion.weights.stress
        + thresholds.fusion.weights.vitals
        + thresholds.fusion.weights.tremor
    )
    assert total_weight == pytest.approx(1.0)

    pins = load_hardware_pins_config(hardware_pins_path)
    assert pins.i2c_bus == 1
    assert pins.devices.mpu6050.address == "0x68"
    assert pins.devices.max30102.address == "0x57"
    assert pins.devices.ads1115_ecg.address == "0x48"
    assert pins.devices.ads1115_ecg.vref_v == pytest.approx(3.3)
    assert pins.devices.max30205.address == "0x49"
    assert pins.devices.mlx90614 is not None
    assert pins.devices.mlx90614.address == "0x5A"
    assert pins.pins.ad8232_lo_plus_gpio == 17
    assert pins.pins.ad8232_lo_minus_gpio == 27

    calib = load_calibration_offsets(calibration_offsets_path)
    assert calib.offsets.hr_bpm_offset == pytest.approx(0.0)


def test_missing_or_invalid_thresholds_raises_config_error(tmp_path: Path):
    with pytest.raises(ConfigError):
        load_thresholds_config(tmp_path / "missing.yaml")

    bad_yaml = tmp_path / "bad_weights.yaml"
    bad_yaml.write_text(
        """
schema_version: "1.0"
assessment:
  max_duration_sec: 90
  consent_timeout_sec: 15
  baseline_sec: 30
  tremor_sec: 20
  alertness_sec: 30
  retest_cooldown_sec: 900
  sampling_rates_hz: {mpu6050: 100.0, max30102: 100.0, ecg: 125.0, max30205: 5.0, camera: 30.0}
quality_gate:
  min_luma: 55.0
  max_luma: 240.0
  max_yaw_deg: 18.0
  max_pitch_deg: 18.0
  max_roll_deg: 15.0
  max_motion_px: 12.0
  min_face_confidence: 0.7
eye_alertness:
  ear_closed_threshold: 0.21
  perclos_caution_pct: 15.0
  perclos_unfit_pct: 30.0
  mar_yawn_threshold: 0.65
  yawn_min_duration_sec: 1.0
  yawns_caution_count: 2
  yawns_unfit_count: 4
  head_droop_pitch_deg: 18.0
  chin_nose_ratio_min: 0.78
vitals:
  hr_min_bpm: 48.0
  hr_caution_high_bpm: 100.0
  hr_max_bpm: 115.0
  spo2_min_pct: 95.0
  spo2_unfit_pct: 92.0
  skin_temp_min_c: 32.0
  skin_temp_caution_high_c: 37.4
  skin_temp_max_c: 37.8
stress:
  hrv_caution_ms: 42.0
  hrv_unfit_ms: 25.0
  classifier_caution_prob: 0.55
  classifier_unfit_prob: 0.75
tremor:
  band_hz: [4.0, 12.0]
  gyro_power_caution: 0.08
  gyro_power_unfit: 0.20
  camera_energy_caution: 0.08
  camera_energy_unfit: 0.20
  cross_check_margin: 0.12
rppg:
  enabled: false
  method: "POS"
  cross_check_margin_bpm: 12.0
fusion:
  weights: {fatigue: 0.9, stress: 0.9, vitals: 0.1, tremor: 0.1}
  caution_score_threshold: 0.35
  unfit_score_threshold: 0.65
  max_uncertain_before_caution: 1
  hard_unfit_on_critical_vitals: true
""",
        encoding="utf-8",
    )
    with pytest.raises(ConfigError):
        load_thresholds_config(bad_yaml)


def test_save_and_load_calibration_offsets(tmp_path: Path):
    target = tmp_path / "calibration_offsets.json"
    calib = CalibrationOffsets(
        reference_device="Fluke ProSim",
        offsets={
            "hr_bpm_offset": -1.5,
            "spo2_pct_offset": 0.4,
            "skin_temp_c_offset": -0.2,
            "ecg_mv_offset": 0.05,
            "gyro_bias_dps": [0.05, -0.02, 0.01],
            "accel_bias_g": [0.0, 0.0, 0.0],
        },
    )
    save_calibration_offsets(calib, target)
    loaded = load_calibration_offsets(target)
    assert loaded.reference_device == "Fluke ProSim"
    assert loaded.offsets.hr_bpm_offset == pytest.approx(-1.5)
    assert loaded.offsets.gyro_bias_dps == pytest.approx([0.05, -0.02, 0.01])
