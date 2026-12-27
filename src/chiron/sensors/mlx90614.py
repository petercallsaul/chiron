"""Melexis MLX90614 non-contact infrared skin and ambient temperature sensor driver."""

from __future__ import annotations

import math
import statistics
import time
from collections import deque
from collections.abc import Callable

from chiron.core.config_loader import CalibrationOffsets
from chiron.core.schemas import SensorSample, SensorType, utc_now
from chiron.sensors.i2c_bus import BaseI2CSensorDriver, I2CBus, SensorIOError

_REG_TA = 0x06     # Ambient temperature
_REG_TOBJ1 = 0x07  # Object (skin) temperature
_MLX_ERR_FLAG = 0x8000


def _crc8_smbus(data: list[int]) -> int:
    """Compute SMBus PEC CRC-8 (polynomial 0x07) for MLX90614 packet validation."""
    crc = 0
    for byte in data:
        crc ^= byte & 0xFF
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x07) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


class MLX90614Driver(BaseI2CSensorDriver):
    """I2C driver for MLX90614 infrared human skin / ambient temperature sensor at address 0x5A."""

    def __init__(
        self,
        *,
        bus_num: int = 1,
        address: int | str = 0x5A,
        calibration: CalibrationOffsets | None = None,
        bus_factory: Callable[[int], I2CBus] | None = None,
    ) -> None:
        super().__init__(
            name="MLX90614",
            sensor_type=SensorType.MAX30205,  # Populates skin_temp_c in the assessment pipeline
            address=address,
            bus_num=bus_num,
            bus_factory=bus_factory,
        )
        self._calibration = calibration or CalibrationOffsets()
        self._temp_history: deque[float] = deque(maxlen=5)
        self._last_valid_temp_c: float | None = None
        self._pending_step_c: float | None = None

    def apply_calibration(self, offsets: CalibrationOffsets) -> None:
        """Update active skin temperature calibration offset."""
        self._calibration = offsets

    def _read_word_checked(self, bus: I2CBus, reg: int) -> int:
        raw_smbus = getattr(bus, "_bus", None)
        if raw_smbus is not None and hasattr(raw_smbus, "i2c_rdwr"):
            try:
                import smbus2  # type: ignore[import-not-found]
            except ImportError:
                smbus2 = None
            if smbus2 is not None:
                try:
                    w = smbus2.i2c_msg.write(self._address, [reg])
                    r = smbus2.i2c_msg.read(self._address, 3)
                    raw_smbus.i2c_rdwr(w, r)
                    pkt = list(r)
                    if len(pkt) != 3:
                        raise SensorIOError(f"MLX90614 short SMBus packet len={len(pkt)}")
                    lsb, msb, pec = pkt[0], pkt[1], pkt[2]
                    expected = _crc8_smbus(
                        [(self._address << 1) & 0xFF, reg & 0xFF, ((self._address << 1) | 1) & 0xFF, lsb, msb]
                    )
                    if expected != pec:
                        raise SensorIOError(
                            f"MLX90614 PEC mismatch reg={reg:#x}: got={pec:#x}, expected={expected:#x}"
                        )
                    return lsb | (msb << 8)
                except SensorIOError:
                    raise
                except Exception as exc:
                    raise SensorIOError(f"MLX90614 PEC read failed at {self._address:#x}: {exc}") from exc
        return int(bus.read_word_data(self._address, reg))

    def _configure_device(self, bus: I2CBus) -> None:
        # Probe reading ambient temperature register
        raw = self._read_word_checked(bus, _REG_TA)
        if raw is None or raw == 0 or (raw & _MLX_ERR_FLAG) != 0:
            raise SensorIOError(f"MLX90614 communication check failed at {self._address:#x}")

    def _probe_device(self, bus: I2CBus) -> bool:
        try:
            val = self._read_word_checked(bus, _REG_TA)
            return val is not None and 0 < val < 0xFFFF and (int(val) & _MLX_ERR_FLAG) == 0
        except Exception:
            return False

    def read_sample(self) -> SensorSample:
        bus = self._require_bus()
        raw_obj = 0
        raw_amb = 0
        last_exc: Exception | None = None
        for attempt in range(3):
            try:
                raw_obj = self._read_word_checked(bus, _REG_TOBJ1)
                raw_amb = self._read_word_checked(bus, _REG_TA)
                if (
                    0 < raw_obj < 0xFFFF
                    and 0 < raw_amb < 0xFFFF
                    and (raw_obj & _MLX_ERR_FLAG) == 0
                    and (raw_amb & _MLX_ERR_FLAG) == 0
                ):
                    last_exc = None
                    break
                last_exc = SensorIOError(
                    f"MLX90614 error word obj={raw_obj:#x} amb={raw_amb:#x}"
                )
            except Exception as exc:
                last_exc = exc
            if attempt < 2:
                time.sleep(0.002)

        if last_exc is not None and self._last_valid_temp_c is None:
            raise SensorIOError(f"Failed to read MLX90614 at {self._address:#x}: {last_exc}") from last_exc

        err_bit = bool(
            last_exc is not None
            or raw_obj <= 0
            or raw_obj >= 0xFFFF
            or raw_amb <= 0
            or raw_amb >= 0xFFFF
            or (raw_obj & _MLX_ERR_FLAG)
            or (raw_amb & _MLX_ERR_FLAG)
        )
        # Conversion formula from Melexis datasheet: T_celsius = (RAM_data * 0.02) - 273.15
        temp_c = (raw_obj * 0.02) - 273.15
        amb_c = (raw_amb * 0.02) - 273.15

        off = getattr(self._calibration, "offsets", None)
        temp_offset = float(getattr(off, "skin_temp_c_offset", 0.0) or 0.0)
        calibrated_temp_c = temp_c + temp_offset
        quality_ok = (
            not err_bit
            and math.isfinite(calibrated_temp_c)
            and (15.0 <= calibrated_temp_c <= 50.0)
        )
        if quality_ok and self._last_valid_temp_c is not None:
            if abs(calibrated_temp_c - self._last_valid_temp_c) > 8.0:
                if (
                    self._pending_step_c is not None
                    and abs(calibrated_temp_c - self._pending_step_c) <= 4.0
                ):
                    self._pending_step_c = None
                else:
                    # Require 2 consecutive readings before accepting an abrupt >8C jump
                    self._pending_step_c = calibrated_temp_c
                    quality_ok = False
            else:
                self._pending_step_c = None

        if quality_ok:
            self._temp_history.append(calibrated_temp_c)
            safe_temp_c = float(statistics.median(self._temp_history))
            self._last_valid_temp_c = safe_temp_c
        else:
            if self._last_valid_temp_c is None:
                raise SensorIOError(
                    f"MLX90614 invalid temperature reading ({calibrated_temp_c:.2f} C) at {self._address:#x}"
                )
            safe_temp_c = self._last_valid_temp_c

        return SensorSample(
            sensor_type=SensorType.MAX30205,
            timestamp_utc=utc_now(),
            values={"skin_temp_c": round(safe_temp_c, 4)}
            | ({} if err_bit else {"ambient_temp_c": round(amb_c, 4)}),
            quality_ok=quality_ok,
            source="hardware",
        )
