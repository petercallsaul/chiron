"""Unified sensor suite manager switching cleanly between mock and Pi hardware I2C drivers."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

import numpy as np

from chiron.core.config_loader import CalibrationOffsets, HardwarePinsConfig
from chiron.core.schemas import MockProfile, SensorType, VitalsReading, utc_now
from chiron.sensors.ads1115_ecg import ADS1115ECGDriver
from chiron.sensors.i2c_bus import I2CBus, SensorIOError
from chiron.sensors.interfaces import SensorInterface
from chiron.sensors.max30102 import MAX30102Driver
from chiron.sensors.max30205 import MAX30205Driver
from chiron.sensors.mock_sensors import MockSensorSuite
from chiron.sensors.mpu6050 import MPU6050Driver

LOGGER = logging.getLogger(__name__)


# Below this an infrared or contact probe is looking at the room, not at skin.
SKIN_CONTACT_MIN_C = 28.0
_TEMP_GLITCH_HOLD_SEC = 3.0


def _measured(val: Any, vmin: float, vmax: float) -> float | None:
    """Return a finite in-range measurement, or None. Never substitutes or clamps a value."""
    try:
        f = float(val)
    except (TypeError, ValueError):
        return None
    return f if np.isfinite(f) and vmin <= f <= vmax else None


def _positive(val: Any, vmax: float) -> float | None:
    """Drivers use 0.0 for "no reading"; translate that to None."""
    f = _measured(val, 0.0, vmax)
    return round(f, 2) if f else None


class SensorSuiteManager:
    """Facade exposing identical methods across `mock` simulator and `hardware` I2C drivers."""

    def __init__(
        self,
        mode: str = "mock",
        pins_config: HardwarePinsConfig | None = None,
        calibration: CalibrationOffsets | None = None,
        bus_factory: Callable[[int], I2CBus] | None = None,
        seed: int | None = None,
    ) -> None:
        if mode not in ("mock", "hardware"):
            raise ValueError(f"Unsupported sensor mode '{mode}'; expected 'mock' or 'hardware'")

        self._mode = mode
        self._pins_config = pins_config
        self._calibration = calibration or CalibrationOffsets()
        self._mock_suite: MockSensorSuite | None = None
        self._mpu: MPU6050Driver | None = None
        self._last_skin_temp: tuple[float, float] | None = None
        self._last_reconnect_attempt: dict[SensorType, float] = {}
        self._consecutive_read_errors: dict[SensorType, int] = {}
        self._reconnect_cooldown_sec = 2.0

        if mode == "mock":
            self._mock_suite = MockSensorSuite(calibration=self._calibration, seed=seed)
            self.drivers: dict[SensorType, SensorInterface] = self._mock_suite.drivers
        else:
            bus_num = pins_config.i2c_bus if pins_config else 1
            mpu_cfg = pins_config.devices.mpu6050 if pins_config else None
            ppg_cfg = pins_config.devices.max30102 if pins_config else None
            ecg_cfg = pins_config.devices.ads1115_ecg if pins_config else None
            tmp_cfg = pins_config.devices.max30205 if pins_config else None

            self._mpu = MPU6050Driver(
                bus_num=bus_num,
                address=mpu_cfg.address if mpu_cfg else 0x68,
                gyro_range_dps=mpu_cfg.gyro_range_dps if mpu_cfg else 250,
                accel_range_g=mpu_cfg.accel_range_g if mpu_cfg else 2,
                sample_rate_hz=mpu_cfg.sample_rate_hz if mpu_cfg else 100.0,
                calibration=self._calibration,
                bus_factory=bus_factory,
            )
            max30102 = MAX30102Driver(
                bus_num=bus_num,
                address=ppg_cfg.address if ppg_cfg else 0x57,
                led_brightness=ppg_cfg.led_brightness if ppg_cfg else 60,
                sample_rate_hz=ppg_cfg.sample_rate_hz if ppg_cfg else 100.0,
                calibration=self._calibration,
                bus_factory=bus_factory,
            )
            ads1115 = ADS1115ECGDriver(
                bus_num=bus_num,
                address=ecg_cfg.address if ecg_cfg else 0x48,
                channel=ecg_cfg.channel if ecg_cfg else 0,
                gain=ecg_cfg.gain if ecg_cfg else 1,
                sample_rate_hz=ecg_cfg.sample_rate_hz if ecg_cfg else 125.0,
                vref_v=ecg_cfg.vref_v if ecg_cfg else 3.3,
                midrail_v=ecg_cfg.midrail_v if ecg_cfg else 1.65,
                ad8232_gain_v_per_mv=ecg_cfg.ad8232_gain_v_per_mv if ecg_cfg else 1.1,
                lo_plus_gpio=pins_config.pins.ad8232_lo_plus_gpio if pins_config else 17,
                lo_minus_gpio=pins_config.pins.ad8232_lo_minus_gpio if pins_config else 27,
                calibration=self._calibration,
                bus_factory=bus_factory,
            )
            max30205 = MAX30205Driver(
                bus_num=bus_num,
                address=tmp_cfg.address if tmp_cfg else 0x49,
                calibration=self._calibration,
                bus_factory=bus_factory,
            )
            self.drivers = {
                SensorType.MPU6050: self._mpu,
                SensorType.MAX30102: max30102,
                SensorType.ADS1115_ECG: ads1115,
                SensorType.MAX30205: max30205,
            }

    @property
    def mode(self) -> str:
        return self._mode

    def connect_all(self) -> None:
        if self._mock_suite is not None:
            self._mock_suite.connect_all()
            return
        errors: list[str] = []
        for stype, driver in list(self.drivers.items()):
            try:
                driver.connect()
            except Exception as exc:
                # If MAX30205 failed at 0x49, attempt auto-fallback to MLX90614 at 0x5A
                if stype == SensorType.MAX30205 and driver.name == "MAX30205":
                    try:
                        from chiron.sensors.mlx90614 import MLX90614Driver

                        mlx = MLX90614Driver(
                            bus_num=getattr(driver, "_bus_num", 1),
                            address=0x5A,
                            calibration=self._calibration,
                            bus_factory=getattr(driver, "_bus_factory", None),
                        )
                        mlx.connect()
                        self.drivers[SensorType.MAX30205] = mlx
                        LOGGER.info("Auto-detected and connected MLX90614 (0x5A) as skin temperature sensor.")
                        continue
                    except Exception:
                        pass
                errors.append(f"{driver.name}: {exc}")
                LOGGER.warning("Sensor %s failed to connect: %s", driver.name, exc)
        if errors and len(errors) == len(self.drivers):
            raise SensorIOError(f"All sensors failed to connect: {'; '.join(errors)}")

    def disconnect_all(self) -> None:
        if self._mock_suite is not None:
            self._mock_suite.disconnect_all()
            return
        for driver in self.drivers.values():
            try:
                driver.disconnect()
            except Exception as exc:
                LOGGER.debug("Error disconnecting %s: %s", driver.name, exc)

    def health_check_all(self) -> dict[SensorType, bool]:
        return {stype: driver.health_check() for stype, driver in self.drivers.items()}

    def set_profile(self, profile: MockProfile) -> None:
        if self._mock_suite is not None:
            self._mock_suite.set_profile(profile)

    def get_profile(self) -> MockProfile:
        if self._mock_suite is not None:
            return self._mock_suite.get_profile()
        return MockProfile.FIT

    def apply_calibration(self, offsets: CalibrationOffsets) -> None:
        self._calibration = offsets
        if self._mock_suite is not None:
            self._mock_suite.apply_calibration(offsets)
            return
        for driver in self.drivers.values():
            apply_fn = getattr(driver, "apply_calibration", None)
            if callable(apply_fn):
                apply_fn(offsets)

    def _ensure_driver_connected(self, stype: SensorType, driver: SensorInterface) -> bool:
        """Attempt throttled hot-reconnect for hardware drivers that failed at startup or dropped."""
        if getattr(driver, "is_connected", True):
            return True
        now = time.monotonic()
        last_try = self._last_reconnect_attempt.get(stype)
        if last_try is not None and (now - last_try) < self._reconnect_cooldown_sec:
            return False
        self._last_reconnect_attempt[stype] = now
        try:
            driver.connect()
            self._consecutive_read_errors[stype] = 0
            LOGGER.info("Auto-reconnected %s sensor on I2C bus.", driver.name)
            return True
        except Exception as exc:
            if stype == SensorType.MAX30205 and driver.name == "MAX30205":
                try:
                    from chiron.sensors.mlx90614 import MLX90614Driver

                    mlx = MLX90614Driver(
                        bus_num=getattr(driver, "_bus_num", 1),
                        address=0x5A,
                        calibration=self._calibration,
                        bus_factory=getattr(driver, "_bus_factory", None),
                    )
                    mlx.connect()
                    self.drivers[SensorType.MAX30205] = mlx
                    self._consecutive_read_errors[stype] = 0
                    LOGGER.info("Hot-detected MLX90614 (0x5A) as skin temperature sensor.")
                    return True
                except Exception:
                    pass
            LOGGER.debug("Auto-reconnect failed for %s: %s", driver.name, exc)
            return False

    def _read_hardware(self, stype: SensorType) -> tuple[dict[str, float], bool]:
        """Read one sample as (values, quality_ok), reconnecting the driver if needed."""
        driver = self.drivers.get(stype)
        if driver is None or not self._ensure_driver_connected(stype, driver):
            return {}, False
        driver = self.drivers[stype]  # reconnecting may have swapped in the MLX90614
        try:
            sample = driver.read_sample()
            self._consecutive_read_errors[stype] = 0
            return sample.values, sample.quality_ok
        except Exception as exc:
            LOGGER.warning("%s read failed in read_vitals: %s", driver.name, exc)
            err_count = self._consecutive_read_errors.get(stype, 0) + 1
            self._consecutive_read_errors[stype] = err_count
            if err_count >= 3:
                try:
                    driver.disconnect()
                except Exception:
                    pass
                self._consecutive_read_errors[stype] = 0
            return {}, False

    def read_vitals(self) -> VitalsReading:
        if self._mock_suite is not None:
            return self._mock_suite.read_vitals()

        ppg, ppg_ok = self._read_hardware(SensorType.MAX30102)
        ecg, ecg_ok = self._read_hardware(SensorType.ADS1115_ECG)
        temp, temp_ok = self._read_hardware(SensorType.MAX30205)
        if not ppg and not ecg and not temp:
            raise SensorIOError("All vital sign sensors failed to produce a reading")

        # Only values the drivers vouch for are reported; anything else is None ("not measured").
        # Old readings and textbook defaults must never stand in for a measurement.
        ppg = ppg if ppg_ok else {}
        ecg = ecg if ecg_ok else {}
        hr_bpm = _positive(ppg.get("hr_bpm"), 260.0)
        if hr_bpm is None:
            hr_bpm = _positive(ecg.get("hr_bpm"), 260.0)
        ecg_mv = _measured(ecg.get("ecg_mv"), -20.0, 20.0)
        return VitalsReading(
            hr_bpm=hr_bpm,
            spo2_pct=_positive(ppg.get("spo2_pct"), 100.0),
            skin_temp_c=self._skin_temperature(temp.get("skin_temp_c") if temp_ok else None),
            ecg_mv=None if ecg_mv is None else round(ecg_mv, 3),
            ecg_hrv_ms=_positive(ecg.get("ecg_hrv_ms"), 300.0),
            timestamp_utc=utc_now(),
        )

    def _skin_temperature(self, temp_c: float | None) -> float | None:
        """Accept skin temperatures only; bridge single I2C glitches for a moment."""
        now = time.monotonic()
        value = _measured(temp_c, -273.0, 1000.0)
        if value is not None:
            in_range = SKIN_CONTACT_MIN_C <= value <= 45.0
            self._last_skin_temp = (now, round(value, 2)) if in_range else None
        elif self._last_skin_temp and now - self._last_skin_temp[0] > _TEMP_GLITCH_HOLD_SEC:
            self._last_skin_temp = None
        return self._last_skin_temp[1] if self._last_skin_temp else None

    def read_stress_waveforms(self) -> dict[str, tuple[np.ndarray, float]] | None:
        """Return the measured pulse and ECG traces, or None unless both hold real heartbeats."""
        out: dict[str, tuple[np.ndarray, float]] = {}
        for key, stype in (("bvp", SensorType.MAX30102), ("ecg", SensorType.ADS1115_ECG)):
            waveform_fn = getattr(self.drivers.get(stype), "waveform", None)
            trace = waveform_fn() if callable(waveform_fn) else None
            if trace is None:
                return None
            out[key] = trace
        return out

    def read_imu_sample(self) -> dict[str, float]:
        """Read one IMU sample dictionary with throttled hot-reconnect on hardware."""
        if self._mock_suite is not None:
            mpu = self._mock_suite.drivers.get(SensorType.MPU6050)
            return mpu.read_sample().values if mpu is not None else {}
        return self._read_hardware(SensorType.MPU6050)[0]

    def read_imu_window(
        self,
        duration_sec: float,
        sample_rate_hz: float = 100.0,
    ) -> np.ndarray:
        if self._mock_suite is not None:
            return self._mock_suite.read_imu_window(duration_sec, sample_rate_hz=sample_rate_hz)
        if self._mpu is None or not self._ensure_driver_connected(SensorType.MPU6050, self._mpu):
            return np.empty((0, 3), dtype=np.float64)
        try:
            return self._mpu.read_window(duration_sec, sample_rate_hz=sample_rate_hz)
        except Exception as exc:
            LOGGER.warning("MPU6050 read_window failed: %s", exc)
            return np.empty((0, 3), dtype=np.float64)
