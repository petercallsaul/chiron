import numpy as np
import pytest

from chiron.core.config_loader import CalibrationOffsets
from chiron.core.schemas import MockProfile, SensorType
from chiron.sensors.interfaces import SensorInterface
from chiron.sensors.mock_sensors import MockSensorSuite


def test_mock_sensor_suite_implements_sensor_interface():
    suite = MockSensorSuite()
    suite.connect_all()
    assert set(suite.drivers.keys()) == {
        SensorType.MPU6050,
        SensorType.MAX30102,
        SensorType.ADS1115_ECG,
        SensorType.MAX30205,
    }
    for driver in suite.drivers.values():
        assert isinstance(driver, SensorInterface)
        assert driver.is_mock is True
        assert driver.health_check() is True
    suite.disconnect_all()


def test_mock_sensor_profiles_change_outputs():
    suite = MockSensorSuite(seed=42)
    suite.connect_all()

    suite.set_profile(MockProfile.FIT)
    fit_vitals = suite.read_vitals()
    fit_imu = suite.read_imu_window(duration_sec=2.0, sample_rate_hz=100.0)

    suite.set_profile(MockProfile.UNFIT_VITALS)
    unfit_vitals = suite.read_vitals()

    assert fit_vitals.spo2_pct >= 96.0
    assert unfit_vitals.spo2_pct < 92.0
    assert unfit_vitals.hr_bpm > fit_vitals.hr_bpm
    assert unfit_vitals.ecg_hrv_ms < fit_vitals.ecg_hrv_ms

    suite.set_profile(MockProfile.UNFIT_TREMOR)
    tremor_imu = suite.read_imu_window(duration_sec=2.0, sample_rate_hz=100.0)
    assert np.std(tremor_imu[:, 0]) > np.std(fit_imu[:, 0]) * 3.0


def test_calibration_offsets_shift_vitals():
    suite = MockSensorSuite(seed=7)
    suite.connect_all()
    suite.set_profile(MockProfile.FIT)
    baseline = suite.read_vitals()

    offsets = CalibrationOffsets(
        reference_device="test-ref",
        offsets={
            "hr_bpm_offset": -5.0,
            "spo2_pct_offset": -1.0,
            "skin_temp_c_offset": 0.5,
            "ecg_mv_offset": 0.15,
            "gyro_bias_dps": [0.0, 0.0, 0.0],
            "accel_bias_g": [0.0, 0.0, 0.0],
        },
    )
    suite.apply_calibration(offsets)
    calibrated = suite.read_vitals()

    assert calibrated.hr_bpm == pytest.approx(baseline.hr_bpm - 5.0, abs=0.6)
    assert calibrated.skin_temp_c == pytest.approx(baseline.skin_temp_c + 0.5, abs=0.15)
    assert calibrated.ecg_mv == pytest.approx(baseline.ecg_mv + 0.15, abs=0.35)
