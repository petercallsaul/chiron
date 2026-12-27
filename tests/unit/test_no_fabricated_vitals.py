"""A sensor with nothing to measure must report "not measured", never a plausible number."""

import numpy as np
import pytest

from chiron.api.screening_runner import _mean_vitals
from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import SensorSample, SensorType, SignalStatus, VitalsReading
from chiron.fusion.fusion_engine import evaluate_stress_verdict, evaluate_vitals_verdict
from chiron.sensors.ads1115_ecg import (
    ADS1115ECGDriver,
    estimate_hr_from_ecg,
    estimate_hrv_rmssd_ms,
)
from chiron.sensors.manager import SensorSuiteManager
from chiron.sensors.max30102 import estimate_hr_spo2
from chiron.sensors.mpu6050 import MPU6050Driver


def _ecg(hr_bpm: float, fs: float, *, sec: float = 10.0, noise: float = 0.05, seed: int = 0):
    t = np.arange(0.0, sec, 1.0 / fs)
    beats = np.arange(0.3, sec, 60.0 / hr_bpm)
    qrs = sum(np.exp(-(((t - b) / 0.012) ** 2)) for b in beats)
    t_wave = sum(0.25 * np.exp(-(((t - b - 0.25) / 0.05) ** 2)) for b in beats)
    return t, qrs + t_wave + np.random.default_rng(seed).normal(0.0, noise, len(t))


@pytest.mark.parametrize("shared_noise", [0.0, 60.0])
def test_noise_from_an_empty_pulse_sensor_is_not_a_heartbeat(shared_noise):
    rng = np.random.default_rng(7)
    accepted = 0
    for _ in range(300):
        common = rng.normal(0.0, shared_noise, 200)
        red = 27000.0 + 0.9 * common + rng.normal(0.0, 30.0, 200)
        ir = 30000.0 + common + rng.normal(0.0, 30.0, 200)
        accepted += estimate_hr_spo2(red, ir, sample_rate_hz=25.0)[2]
    assert accepted <= 1  # before the fix: about 86 percent


@pytest.mark.parametrize("hr_bpm", [48, 60, 75, 100, 140, 170])
def test_real_pulse_is_still_measured(hr_bpm):
    t = np.arange(200) / 25.0
    beat = 2.0 * np.pi * hr_bpm / 60.0 * t
    wave = np.sin(beat) + 0.45 * np.sin(2.0 * beat - 1.2)
    rng = np.random.default_rng(hr_bpm)
    ir = 60000.0 + 600.0 * wave + rng.normal(0.0, 30.0, 200)
    red = 55000.0 + 270.0 * wave + rng.normal(0.0, 30.0, 200)
    hr, spo2, ok = estimate_hr_spo2(red, ir, sample_rate_hz=25.0)
    assert ok is True
    assert hr == pytest.approx(hr_bpm, abs=3.0)
    assert 94.0 <= spo2 <= 100.0


def test_implausible_red_ir_ratio_gives_no_spo2_instead_of_70_percent():
    wave = np.sin(2.0 * np.pi * 1.2 * np.arange(200) / 25.0)
    hr, spo2, ok = estimate_hr_spo2(55000 + 1500 * wave, 60000 + 600 * wave, sample_rate_hz=25.0)
    assert ok is True and hr == pytest.approx(72.0, abs=3.0)
    assert spo2 == 0.0


def test_ecg_noise_and_mains_hum_are_not_heartbeats():
    rng = np.random.default_rng(3)
    t = np.arange(1250) / 125.0
    traces = [rng.normal(0.0, 0.05, 1250) for _ in range(200)]
    traces += [np.sin(2.0 * np.pi * f * t) + rng.normal(0.0, 0.02, 1250) for f in (8, 25, 50, 60)]
    traces.append(np.zeros(1250))
    assert [estimate_hr_from_ecg(x, sample_rate_hz=125.0) for x in traces] == [0.0] * len(traces)
    assert estimate_hrv_rmssd_ms(np.array([]), sample_rate_hz=125.0) == 0.0


@pytest.mark.parametrize("hr_bpm", [50, 70, 110, 150])
@pytest.mark.parametrize("polarity", [1.0, -1.0])
def test_real_ecg_is_still_measured(hr_bpm, polarity):
    _, ecg = _ecg(hr_bpm, 125.0)
    assert estimate_hr_from_ecg(polarity * ecg, sample_rate_hz=125.0) == pytest.approx(hr_bpm, abs=2)


def test_ecg_rate_uses_real_timestamps_not_the_configured_rate():
    driver = ADS1115ECGDriver(sample_rate_hz=125.0)
    t, ecg = _ecg(70.0, 90.0)  # Linux only managed 90 Hz
    driver._ecg_buffer.extend(ecg)
    driver._ecg_timestamps.extend(1000.0 + t)
    trace, fs = driver._uniform_trace(10.0)
    assert estimate_hr_from_ecg(trace, sample_rate_hz=fs) == pytest.approx(70.0, abs=2.0)


def _stub_suite(readings: dict[SensorType, tuple[dict[str, float], bool]]) -> SensorSuiteManager:
    mgr = SensorSuiteManager(mode="hardware")

    class _Stub:
        name = "stub"
        is_connected = True
        is_mock = False

        def __init__(self, stype):
            self.stype = stype

        def read_sample(self):
            values, ok = readings[self.stype]
            return SensorSample(sensor_type=self.stype, values=values, quality_ok=ok)

    mgr.drivers = {stype: _Stub(stype) for stype in readings}
    return mgr


def test_vitals_are_none_after_the_wearer_takes_the_sensors_off():
    readings = {
        SensorType.MAX30102: ({"hr_bpm": 72.0, "spo2_pct": 98.0}, True),
        SensorType.ADS1115_ECG: ({"ecg_mv": 0.4, "ecg_hrv_ms": 45.0}, True),
        SensorType.MAX30205: ({"skin_temp_c": 33.5}, True),
    }
    mgr = _stub_suite(readings)
    worn = mgr.read_vitals()
    assert (worn.hr_bpm, worn.spo2_pct, worn.skin_temp_c) == (72.0, 98.0, 33.5)

    readings[SensorType.MAX30102] = ({"hr_bpm": 81.0, "spo2_pct": 70.0}, False)
    readings[SensorType.ADS1115_ECG] = ({"ecg_mv": 0.0, "ecg_hrv_ms": 0.0}, False)
    readings[SensorType.MAX30205] = ({"skin_temp_c": 20.15}, True)  # aimed at the room
    off = mgr.read_vitals().model_dump(exclude={"timestamp_utc"})
    assert set(off.values()) == {None}


def test_baseline_average_ignores_gaps_and_needs_enough_real_samples():
    good = VitalsReading(hr_bpm=70.0, skin_temp_c=33.0)
    avg = _mean_vitals([good] * 5 + [VitalsReading()] * 5)
    assert avg.hr_bpm == 70.0
    assert avg.spo2_pct is None
    assert _mean_vitals([good] + [VitalsReading()] * 9).hr_bpm is None


def test_unmeasured_vitals_are_missing_not_critical(thresholds_path):
    thresholds = load_thresholds_config(thresholds_path)
    missing = evaluate_vitals_verdict(VitalsReading(), thresholds)
    assert missing.status == SignalStatus.MISSING and missing.metrics == {}
    partial = evaluate_vitals_verdict(VitalsReading(hr_bpm=70.0, skin_temp_c=33.5), thresholds)
    assert partial.status == SignalStatus.UNCERTAIN
    assert "spo2_pct" not in partial.metrics
    critical = evaluate_vitals_verdict(VitalsReading(spo2_pct=85.0), thresholds)
    assert critical.status == SignalStatus.FAIL  # a real danger still wins over missing data
    assert evaluate_stress_verdict(None).status == SignalStatus.MISSING


def test_gyro_rest_offset_is_learned_only_while_still(monkeypatch):
    clock = [0.0]
    monkeypatch.setattr("chiron.sensors.mpu6050.time.monotonic", lambda: clock[0])
    still, moving = MPU6050Driver(), MPU6050Driver()
    rng = np.random.default_rng(1)
    for i in range(20):
        clock[0] = 0.25 * i
        still._learn_rest_bias(tuple(np.array([1.2, 4.5, 0.2]) + rng.normal(0, 0.15, 3)))
        moving._learn_rest_bias((8.0 * np.sin(i), 4.5, 0.2))
    assert still._rest_bias_dps == pytest.approx((1.2, 4.5, 0.2), abs=0.2)
    assert moving._rest_bias_dps == (0.0, 0.0, 0.0)
