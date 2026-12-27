"""MPU6050 6-axis gyroscope and accelerometer I2C driver for tremor acquisition."""

from __future__ import annotations

import time
from collections import deque
from collections.abc import Callable

import numpy as np

from chiron.core.config_loader import CalibrationOffsets
from chiron.core.schemas import SensorSample, SensorType, utc_now
from chiron.sensors.i2c_bus import BaseI2CSensorDriver, I2CBus, SensorIOError, to_signed_16

_REG_PWR_MGMT_1 = 0x6B
_REG_CONFIG = 0x1A
_DLPF_44HZ = 0x03  # low-pass below 50 Hz so vibration cannot alias into the 4-12 Hz band
_REG_GYRO_CONFIG = 0x1B
_REG_ACCEL_CONFIG = 0x1C
_REG_ACCEL_XOUT_H = 0x3B
_REG_WHO_AM_I = 0x75
_EXPECTED_WHO_AM_I = 0x68
_VALID_WHO_AM_I = (0x68, 0x70, 0x71, 0x72, 0x73)

# A gyro reads a constant non-zero rate at rest. Learn it only while the sensor is truly still.
_REST_SPAN_SEC = 3.0
_REST_MAX_SD_DPS = 0.5
_REST_MAX_BIAS_DPS = 20.0  # MPU6050 datasheet zero-rate tolerance

_GYRO_RANGE_MAP: dict[int, tuple[int, float]] = {
    250: (0x00, 131.0),
    500: (0x08, 65.5),
    1000: (0x10, 32.8),
    2000: (0x18, 16.4),
}

_ACCEL_RANGE_MAP: dict[int, tuple[int, float]] = {
    2: (0x00, 16384.0),
    4: (0x08, 8192.0),
    8: (0x10, 4096.0),
    16: (0x18, 2048.0),
}


class MPU6050Driver(BaseI2CSensorDriver):
    """I2C driver for the InvenSense MPU6050 IMU connected at default address 0x68."""

    def __init__(
        self,
        *,
        bus_num: int = 1,
        address: int | str = 0x68,
        gyro_range_dps: int = 250,
        accel_range_g: int = 2,
        sample_rate_hz: float = 100.0,
        calibration: CalibrationOffsets | None = None,
        bus_factory: Callable[[int], I2CBus] | None = None,
    ) -> None:
        if gyro_range_dps not in _GYRO_RANGE_MAP:
            raise ValueError(f"Unsupported MPU6050 gyro_range_dps: {gyro_range_dps}")
        if accel_range_g not in _ACCEL_RANGE_MAP:
            raise ValueError(f"Unsupported MPU6050 accel_range_g: {accel_range_g}")
        super().__init__(
            name="MPU6050",
            sensor_type=SensorType.MPU6050,
            address=address,
            bus_num=bus_num,
            bus_factory=bus_factory,
        )
        self._gyro_cfg_val, self._gyro_lsb_per_dps = _GYRO_RANGE_MAP[gyro_range_dps]
        self._accel_cfg_val, self._accel_lsb_per_g = _ACCEL_RANGE_MAP[accel_range_g]
        self._sample_rate_hz = sample_rate_hz
        self._rest_history: deque[tuple[float, tuple[float, float, float]]] = deque(maxlen=400)
        self._rest_bias_dps = (0.0, 0.0, 0.0)
        self._calibration = calibration or CalibrationOffsets()

    def apply_calibration(self, offsets: CalibrationOffsets) -> None:
        """Update active gyroscope and accelerometer bias vectors."""
        self._calibration = offsets

    def _learn_rest_bias(self, gyro_dps: tuple[float, float, float]) -> None:
        now = time.monotonic()
        self._rest_history.append((now, gyro_dps))
        while self._rest_history and now - self._rest_history[0][0] > 1.5 * _REST_SPAN_SEC:
            self._rest_history.popleft()
        if len(self._rest_history) < 6 or now - self._rest_history[0][0] < _REST_SPAN_SEC:
            return
        rows = np.asarray([row for _, row in self._rest_history], dtype=np.float64)
        mean = rows.mean(axis=0)
        if np.all(rows.std(axis=0) <= _REST_MAX_SD_DPS) and np.all(np.abs(mean) <= _REST_MAX_BIAS_DPS):
            self._rest_bias_dps = (float(mean[0]), float(mean[1]), float(mean[2]))

    def _configure_device(self, bus: I2CBus) -> None:
        who_am_i = bus.read_byte_data(self._address, _REG_WHO_AM_I)
        if who_am_i not in _VALID_WHO_AM_I:
            raise SensorIOError(
                f"MPU6050/6500 WHO_AM_I mismatch at {self._address:#x}: "
                f"expected one of {[hex(x) for x in _VALID_WHO_AM_I]}, got {who_am_i:#x}"
            )
        bus.write_byte_data(self._address, _REG_PWR_MGMT_1, 0x00)
        bus.write_byte_data(self._address, _REG_CONFIG, _DLPF_44HZ)
        bus.write_byte_data(self._address, _REG_GYRO_CONFIG, self._gyro_cfg_val)
        bus.write_byte_data(self._address, _REG_ACCEL_CONFIG, self._accel_cfg_val)

    def _probe_device(self, bus: I2CBus) -> bool:
        return bus.read_byte_data(self._address, _REG_WHO_AM_I) in _VALID_WHO_AM_I

    def read_sample(self) -> SensorSample:
        bus = self._require_bus()
        raw = bus.read_i2c_block_data(self._address, _REG_ACCEL_XOUT_H, 14)
        if len(raw) < 14:
            raise SensorIOError(f"Expected 14 bytes from MPU6050, got {len(raw)}")

        off = getattr(self._calibration, "offsets", None)
        raw_accel_bias = getattr(off, "accel_bias_g", [0.0, 0.0, 0.0])
        raw_gyro_bias = getattr(off, "gyro_bias_dps", [0.0, 0.0, 0.0])
        accel_bias = (
            [float(b) for b in raw_accel_bias]
            if isinstance(raw_accel_bias, (list, tuple)) and len(raw_accel_bias) >= 3
            else [0.0, 0.0, 0.0]
        )
        gyro_bias = (
            [float(b) for b in raw_gyro_bias]
            if isinstance(raw_gyro_bias, (list, tuple)) and len(raw_gyro_bias) >= 3
            else [0.0, 0.0, 0.0]
        )

        ax_g = to_signed_16(raw[0], raw[1]) / self._accel_lsb_per_g - accel_bias[0]
        ay_g = to_signed_16(raw[2], raw[3]) / self._accel_lsb_per_g - accel_bias[1]
        az_g = to_signed_16(raw[4], raw[5]) / self._accel_lsb_per_g - accel_bias[2]
        die_temp_c = to_signed_16(raw[6], raw[7]) / 340.0 + 36.53
        gx_dps = to_signed_16(raw[8], raw[9]) / self._gyro_lsb_per_dps - gyro_bias[0]
        gy_dps = to_signed_16(raw[10], raw[11]) / self._gyro_lsb_per_dps - gyro_bias[1]
        gz_dps = to_signed_16(raw[12], raw[13]) / self._gyro_lsb_per_dps - gyro_bias[2]

        self._learn_rest_bias((gx_dps, gy_dps, gz_dps))
        gx_dps -= self._rest_bias_dps[0]
        gy_dps -= self._rest_bias_dps[1]
        gz_dps -= self._rest_bias_dps[2]

        raw_vals = (gx_dps, gy_dps, gz_dps, ax_g, ay_g, az_g, die_temp_c)
        quality_ok = all(np.isfinite(v) for v in raw_vals)
        values = {
            "gx_dps": float(gx_dps) if np.isfinite(gx_dps) else 0.0,
            "gy_dps": float(gy_dps) if np.isfinite(gy_dps) else 0.0,
            "gz_dps": float(gz_dps) if np.isfinite(gz_dps) else 0.0,
            "ax_g": float(ax_g) if np.isfinite(ax_g) else 0.0,
            "ay_g": float(ay_g) if np.isfinite(ay_g) else 0.0,
            "az_g": float(az_g) if np.isfinite(az_g) else 0.0,
            "die_temp_c": float(die_temp_c) if np.isfinite(die_temp_c) else 36.5,
        }
        return SensorSample(
            sensor_type=SensorType.MPU6050,
            timestamp_utc=utc_now(),
            values=values,
            quality_ok=quality_ok,
            source="hardware",
        )

    def read_window(
        self,
        duration_sec: float,
        sample_rate_hz: float | None = None,
        *,
        pace: bool | None = None,
    ) -> np.ndarray:
        """Capture an (N, 3) array of gyroscope [gx_dps, gy_dps, gz_dps] readings."""
        rate = float(sample_rate_hz or self._sample_rate_hz)
        if rate <= 0.0:
            raise ValueError("sample_rate_hz must be positive")
        n_samples = max(1, int(round(duration_sec * rate)))
        do_pace = (self._bus_factory is None) if pace is None else pace
        dt = 1.0 / rate

        samples = np.empty((n_samples, 3), dtype=np.float64)
        next_tick = time.perf_counter()
        last_vals: dict[str, float] | None = None
        consecutive_errors = 0
        max_consecutive_errors = 3

        for idx in range(n_samples):
            try:
                vals = self.read_sample().values
                last_vals = vals
                consecutive_errors = 0
            except (SensorIOError, OSError):
                consecutive_errors += 1
                if last_vals is not None and consecutive_errors <= max_consecutive_errors:
                    vals = last_vals
                else:
                    raise

            samples[idx, 0] = vals["gx_dps"]
            samples[idx, 1] = vals["gy_dps"]
            samples[idx, 2] = vals["gz_dps"]
            if do_pace and idx + 1 < n_samples:
                next_tick += dt
                remaining = next_tick - time.perf_counter()
                if remaining > 0.0:
                    time.sleep(remaining)
                elif remaining < -1.0:
                    next_tick = time.perf_counter()
        return samples
