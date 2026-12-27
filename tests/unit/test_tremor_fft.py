from pathlib import Path

import numpy as np
import pytest

from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import MockProfile, SignalStatus
from chiron.ml.tremor_fft import (
    compute_fft_band_power,
    compute_gyro_tremor_power,
    evaluate_tremor_cross_check,
)
from chiron.sensors.mock_sensors import MockSensorSuite


def test_compute_gyro_tremor_power_detects_frequency_and_distinguishes_severity():
    fs = 100.0
    t = np.arange(0.0, 10.0, 1.0 / fs)

    # Low-frequency posture drift (1.0 Hz, outside 4-12 Hz band) -> very low band power
    drift = np.column_stack(
        [2.0 * np.sin(2.0 * np.pi * 1.0 * t), np.zeros_like(t), np.zeros_like(t)]
    )
    drift_power, drift_freq = compute_gyro_tremor_power(drift, sample_rate_hz=fs)
    assert drift_power < 0.02

    # Mild tremor inside band (~1.8 deg/s RMS at 6.0 Hz -> power ~3.24 -> 3.24/25 = 0.13)
    caution_sig = np.column_stack(
        [1.8 * np.sqrt(2.0) * np.sin(2.0 * np.pi * 6.0 * t), np.zeros_like(t), np.zeros_like(t)]
    )
    caution_power, caution_freq = compute_gyro_tremor_power(caution_sig, sample_rate_hz=fs)
    assert 0.08 <= caution_power < 0.20
    assert caution_freq == pytest.approx(6.0, abs=0.25)

    # Strong pathological tremor at 7.5 Hz
    unfit_sig = np.column_stack(
        [
            10.0 * np.sin(2.0 * np.pi * 7.5 * t),
            5.0 * np.cos(2.0 * np.pi * 7.5 * t),
            np.zeros_like(t),
        ]
    )
    unfit_power, unfit_freq = compute_gyro_tremor_power(unfit_sig, sample_rate_hz=fs)
    assert unfit_power >= 0.20
    assert unfit_freq == pytest.approx(7.5, abs=0.25)


def test_fft_band_power_clamps_gracefully_below_nyquist():
    fs = 20.0  # Nyquist = 10 Hz (< 12 Hz upper band edge)
    t = np.arange(0.0, 5.0, 1.0 / fs)
    sig = 5.0 * np.sin(2.0 * np.pi * 6.0 * t)
    norm_power, raw_power, dom_freq = compute_fft_band_power(
        sig, sample_rate_hz=fs, band_hz=(4.0, 12.0), reference_full_scale_power=25.0
    )
    assert raw_power > 0.0
    assert 0.0 <= norm_power <= 1.0
    assert dom_freq == pytest.approx(6.0, abs=0.3)


def test_cross_check_agrees_disagrees_and_flags_retest(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path).tremor

    ok_res = evaluate_tremor_cross_check(
        gyro_band_power=0.02,
        camera_band_energy=0.03,
        dominant_freq_hz=6.0,
        thresholds=cfg,
    )
    assert ok_res.status == SignalStatus.OK
    assert ok_res.retest_required is False

    warn_res = evaluate_tremor_cross_check(
        gyro_band_power=0.11,
        camera_band_energy=0.12,
        dominant_freq_hz=6.5,
        thresholds=cfg,
    )
    assert warn_res.status == SignalStatus.WARN
    assert warn_res.retest_required is False

    fail_res = evaluate_tremor_cross_check(
        gyro_band_power=0.80,
        camera_band_energy=0.75,
        dominant_freq_hz=6.5,
        thresholds=cfg,
    )
    assert fail_res.status == SignalStatus.FAIL
    assert fail_res.retest_required is False

    # Gyro says severe tremor (0.85) while Camera sees calm hands (0.02) -> disagreement > 0.12
    uncertain_res = evaluate_tremor_cross_check(
        gyro_band_power=0.85,
        camera_band_energy=0.02,
        dominant_freq_hz=6.5,
        thresholds=cfg,
    )
    assert uncertain_res.status == SignalStatus.UNCERTAIN
    assert uncertain_res.retest_required is True
    assert uncertain_res.disagreement_delta == pytest.approx(0.83, abs=1e-4)

    # Missing/lost camera hand tracking -> UNCERTAIN + retest
    lost_cam = evaluate_tremor_cross_check(
        gyro_band_power=0.02,
        camera_band_energy=0.0,
        dominant_freq_hz=0.0,
        thresholds=cfg,
        camera_valid=False,
    )
    assert lost_cam.status == SignalStatus.UNCERTAIN
    assert lost_cam.retest_required is True


def test_gyro_tremor_separates_mock_sensor_profiles():
    suite = MockSensorSuite(seed=7)
    suite.connect_all()
    try:
        suite.set_profile(MockProfile.FIT)
        fit_power, _ = compute_gyro_tremor_power(suite.read_imu_window(5.0, sample_rate_hz=100.0))
        suite.set_profile(MockProfile.UNFIT_TREMOR)
        unfit_power, dom_freq = compute_gyro_tremor_power(
            suite.read_imu_window(5.0, sample_rate_hz=100.0)
        )
        assert fit_power < 0.08
        assert unfit_power >= 0.20
        assert dom_freq == pytest.approx(6.5, abs=0.4)
    finally:
        suite.disconnect_all()
