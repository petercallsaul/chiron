"""MAX30205 clinical-grade human body skin temperature I2C sensor driver."""

from __future__ import annotations

import math
from collections.abc import Callable

from chiron.core.config_loader import CalibrationOffsets
from chiron.core.schemas import SensorSample, SensorType, utc_now
from chiron.sensors.i2c_bus import BaseI2CSensorDriver, I2CBus, SensorIOError, to_signed_16

_REG_TEMPERATURE = 0x00
_REG_CONFIG = 0x01
_TEMP_LSB_C = 0.00390625  # 1 / 256 C per LSB


class MAX30205Driver(BaseI2CSensorDriver):
    """I2C driver for Maxim MAX30205 skin temperature sensor at default address 0x49."""

    def __init__(
        self,
        *,
        bus_num: int = 1,
        address: int | str = 0x49,
        calibration: CalibrationOffsets | None = None,
        bus_factory: Callable[[int], I2CBus] | None = None,
    ) -> None:
        super().__init__(
            name="MAX30205",
            sensor_type=SensorType.MAX30205,
            address=address,
            bus_num=bus_num,
            bus_factory=bus_factory,
        )
        self._calibration = calibration or CalibrationOffsets()

    def apply_calibration(self, offsets: CalibrationOffsets) -> None:
        """Update active skin temperature calibration offset."""
        self._calibration = offsets

    def _configure_device(self, bus: I2CBus) -> None:
        _ = bus.read_byte_data(self._address, _REG_CONFIG)
        bus.write_byte_data(self._address, _REG_CONFIG, 0x00)

    def _probe_device(self, bus: I2CBus) -> bool:
        _ = bus.read_byte_data(self._address, _REG_CONFIG)
        return True

    def read_sample(self) -> SensorSample:
        bus = self._require_bus()
        raw = bus.read_i2c_block_data(self._address, _REG_TEMPERATURE, 2)
        if len(raw) < 2:
            raise SensorIOError(f"Expected 2 bytes from MAX30205, got {len(raw)}")

        raw_temp_c = to_signed_16(raw[0], raw[1]) * _TEMP_LSB_C
        off = getattr(self._calibration, "offsets", None)
        temp_offset = float(getattr(off, "skin_temp_c_offset", 0.0) or 0.0)
        calibrated_temp_c = raw_temp_c + temp_offset
        quality_ok = math.isfinite(calibrated_temp_c) and (20.0 <= calibrated_temp_c <= 45.0)
        safe_temp_c = calibrated_temp_c if math.isfinite(calibrated_temp_c) else 36.5

        return SensorSample(
            sensor_type=SensorType.MAX30205,
            timestamp_utc=utc_now(),
            values={"skin_temp_c": round(safe_temp_c, 4)},
            quality_ok=quality_ok,
            source="hardware",
        )
