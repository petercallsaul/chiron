"""Deterministic mock/simulator drivers for all four wrist-worn sensors."""

from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from chiron.core.config_loader import CalibrationOffsets
from chiron.core.schemas import MockProfile, SensorSample, SensorType, VitalsReading, utc_now
from chiron.sensors.interfaces import SensorInterface


@dataclass(frozen=True, slots=True)
class _ProfileParams:
    hr_bpm: float
    spo2_pct: float
    skin_temp_c: float
    ecg_amp_mv: float
    ecg_hrv_ms: float
    tremor_amp_dps: float
    tremor_freq_hz: float
    quality_ok: bool


_PROFILE_TABLE: dict[MockProfile, _ProfileParams] = {
    MockProfile.FIT: _ProfileParams(
        hr_bpm=70.0,
        spo2_pct=98.5,
        skin_temp_c=33.5,
        ecg_amp_mv=1.05,
        ecg_hrv_ms=56.0,
        tremor_amp_dps=0.6,
        tremor_freq_hz=1.2,
        quality_ok=True,
    ),
    MockProfile.CAUTION_FATIGUE: _ProfileParams(
        hr_bpm=82.0,
        spo2_pct=97.0,
        skin_temp_c=33.8,
        ecg_amp_mv=0.95,
        ecg_hrv_ms=36.0,
        tremor_amp_dps=1.2,
        tremor_freq_hz=2.0,
        quality_ok=True,
    ),
    MockProfile.UNFIT_TREMOR: _ProfileParams(
        hr_bpm=86.0,
        spo2_pct=97.5,
        skin_temp_c=33.7,
        ecg_amp_mv=0.95,
        ecg_hrv_ms=34.0,
        tremor_amp_dps=18.0,
        tremor_freq_hz=6.5,
        quality_ok=True,
    ),
    MockProfile.UNFIT_VITALS: _ProfileParams(
        hr_bpm=122.0,
        spo2_pct=89.5,
        skin_temp_c=38.1,
        ecg_amp_mv=0.82,
        ecg_hrv_ms=18.0,
        tremor_amp_dps=2.4,
        tremor_freq_hz=5.0,
        quality_ok=True,
    ),
    MockProfile.UNCERTAIN: _ProfileParams(
        hr_bpm=75.0,
        spo2_pct=96.0,
        skin_temp_c=33.4,
        ecg_amp_mv=0.90,
        ecg_hrv_ms=44.0,
        tremor_amp_dps=4.0,
        tremor_freq_hz=5.5,
        quality_ok=False,
    ),
}


class _MockSensorDriver(SensorInterface):
    """Individual mock sensor implementing SensorInterface backed by MockSensorSuite."""

    def __init__(
        self,
        sensor_type: SensorType,
        sampler: Callable[[], dict[str, float]],
        quality_fn: Callable[[], bool],
    ) -> None:
        self._sensor_type = sensor_type
        self._sampler = sampler
        self._quality_fn = quality_fn
        self._connected = False

    @property
    def name(self) -> str:
        return f"Mock{self._sensor_type.value}"

    @property
    def sensor_type(self) -> SensorType:
        return self._sensor_type

    @property
    def is_mock(self) -> bool:
        return True

    def connect(self) -> None:
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False

    def health_check(self) -> bool:
        return self._connected

    def read_sample(self) -> SensorSample:
        if not self._connected:
            raise RuntimeError(f"{self.name} must be connected before reading")
        return SensorSample(
            sensor_type=self._sensor_type,
            timestamp_utc=utc_now(),
            values=self._sampler(),
            quality_ok=self._quality_fn(),
            source="mock",
        )


class MockSensorSuite:
    """Coordinated simulator for MPU6050, MAX30102, ADS1115+AD8232 ECG, and MAX30205."""

    def __init__(
        self,
        profile: MockProfile = MockProfile.FIT,
        calibration: CalibrationOffsets | None = None,
        seed: int | None = None,
    ) -> None:
        self._profile = profile
        self._calibration = calibration or CalibrationOffsets()
        self._rng = np.random.default_rng(seed)
        self._phase_rad = 0.0
        self._ecg_phase_rad = 0.0
        self.drivers: dict[SensorType, SensorInterface] = {
            SensorType.MPU6050: _MockSensorDriver(
                SensorType.MPU6050,
                self._sample_mpu6050,
                self._is_quality_ok,
            ),
            SensorType.MAX30102: _MockSensorDriver(
                SensorType.MAX30102,
                self._sample_max30102,
                self._is_quality_ok,
            ),
            SensorType.ADS1115_ECG: _MockSensorDriver(
                SensorType.ADS1115_ECG,
                self._sample_ecg,
                self._is_quality_ok,
            ),
            SensorType.MAX30205: _MockSensorDriver(
                SensorType.MAX30205,
                self._sample_temp,
                self._is_quality_ok,
            ),
        }

    def connect_all(self) -> None:
        for driver in self.drivers.values():
            driver.connect()

    def disconnect_all(self) -> None:
        for driver in self.drivers.values():
            driver.disconnect()

    def set_profile(self, profile: MockProfile) -> None:
        self._profile = profile

    def get_profile(self) -> MockProfile:
        return self._profile

    def apply_calibration(self, offsets: CalibrationOffsets) -> None:
        self._calibration = offsets

    def _is_quality_ok(self) -> bool:
        return _PROFILE_TABLE[self._profile].quality_ok

    def _sample_mpu6050(self) -> dict[str, float]:
        params = _PROFILE_TABLE[self._profile]
        self._phase_rad += 0.25
        bias = self._calibration.offsets.gyro_bias_dps
        gx = float(
            params.tremor_amp_dps * np.sin(self._phase_rad)
            + self._rng.normal(0.0, 0.15)
            - bias[0]
        )
        gy = float(
            0.7 * params.tremor_amp_dps * np.cos(self._phase_rad)
            + self._rng.normal(0.0, 0.15)
            - bias[1]
        )
        gz = float(self._rng.normal(0.0, 0.15) - bias[2])
        return {
            "gx_dps": gx,
            "gy_dps": gy,
            "gz_dps": gz,
            "ax_g": float(self._rng.normal(0.0, 0.02)),
            "ay_g": float(self._rng.normal(0.0, 0.02)),
            "az_g": float(1.0 + self._rng.normal(0.0, 0.02)),
        }

    def _sample_max30102(self) -> dict[str, float]:
        params = _PROFILE_TABLE[self._profile]
        off = self._calibration.offsets
        hr_raw = params.hr_bpm + off.hr_bpm_offset + self._rng.normal(0.0, 0.3)
        spo2_raw = params.spo2_pct + off.spo2_pct_offset + self._rng.normal(0.0, 0.08)
        hr = float(np.clip(hr_raw, 35.0, 220.0))
        spo2 = float(np.clip(spo2_raw, 70.0, 100.0))
        return {"hr_bpm": hr, "spo2_pct": spo2}

    def _sample_ecg(self) -> dict[str, float]:
        params = _PROFILE_TABLE[self._profile]
        off = self._calibration.offsets
        self._ecg_phase_rad += 0.18
        ecg_mv = float(
            np.clip(
                0.22 * params.ecg_amp_mv * np.sin(self._ecg_phase_rad)
                + off.ecg_mv_offset
                + self._rng.normal(0.0, 0.015),
                -20.0,
                20.0,
            )
        )
        hrv_ms = float(np.clip(params.ecg_hrv_ms + self._rng.normal(0.0, 1.4), 5.0, 200.0))
        return {"ecg_mv": ecg_mv, "ecg_hrv_ms": hrv_ms}

    def _sample_temp(self) -> dict[str, float]:
        params = _PROFILE_TABLE[self._profile]
        off = self._calibration.offsets
        temp = float(params.skin_temp_c + off.skin_temp_c_offset + self._rng.normal(0.0, 0.03))
        return {"skin_temp_c": temp}

    def read_vitals(self) -> VitalsReading:
        """Read a fused snapshot of HR, SpO2, skin temperature, and AD8232 ECG."""
        ppg = self.drivers[SensorType.MAX30102].read_sample().values
        ecg = self.drivers[SensorType.ADS1115_ECG].read_sample().values
        temp = self.drivers[SensorType.MAX30205].read_sample().values
        return VitalsReading(
            hr_bpm=round(ppg["hr_bpm"], 2),
            spo2_pct=round(ppg["spo2_pct"], 2),
            skin_temp_c=round(temp["skin_temp_c"], 2),
            ecg_mv=round(ecg["ecg_mv"], 3),
            ecg_hrv_ms=round(ecg["ecg_hrv_ms"], 2),
            timestamp_utc=utc_now(),
        )

    def read_imu_window(
        self,
        duration_sec: float,
        sample_rate_hz: float = 100.0,
    ) -> np.ndarray:
        """Generate an (N, 3) gyroscope window [gx, gy, gz] in deg/s."""
        params = _PROFILE_TABLE[self._profile]
        n_samples = max(1, int(round(duration_sec * sample_rate_hz)))
        t = np.arange(n_samples, dtype=np.float64) / sample_rate_hz
        omega = 2.0 * np.pi * params.tremor_freq_hz
        bias = np.asarray(self._calibration.offsets.gyro_bias_dps, dtype=np.float64)

        gx = params.tremor_amp_dps * np.sin(omega * t) + self._rng.normal(0.0, 0.25, n_samples)
        gy = 0.7 * params.tremor_amp_dps * np.cos(omega * t) + self._rng.normal(
            0.0, 0.25, n_samples
        )
        gz = 0.3 * params.tremor_amp_dps * np.sin(omega * t + 0.7) + self._rng.normal(
            0.0, 0.2, n_samples
        )
        window = np.column_stack([gx, gy, gz]) - bias
        return window
