"""Shared I2C bus abstraction, helpers, and base driver for Chiron hardware sensors."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol, runtime_checkable

from chiron.core.schemas import SensorType
from chiron.sensors.interfaces import SensorInterface


class SensorIOError(RuntimeError):
    """Raised when an I2C sensor cannot be opened, verified, or read."""


@runtime_checkable
class I2CBus(Protocol):
    """Protocol implemented by hardware SMBus wrappers and unit-test fake buses."""

    def read_byte_data(self, addr: int, reg: int) -> int:
        """Read one byte from register `reg` at 7-bit address `addr`."""

    def read_word_data(self, addr: int, reg: int) -> int:
        """Read 16-bit word from register `reg` at 7-bit address `addr`."""

    def write_byte_data(self, addr: int, reg: int, val: int) -> None:
        """Write one byte `val` to register `reg` at 7-bit address `addr`."""

    def read_i2c_block_data(self, addr: int, reg: int, length: int) -> list[int]:
        """Read `length` consecutive bytes starting at register `reg`."""

    def write_i2c_block_data(self, addr: int, reg: int, data: list[int]) -> None:
        """Write consecutive bytes `data` starting at register `reg`."""

    def close(self) -> None:
        """Release underlying bus resources."""


def to_signed_16(msb: int, lsb: int) -> int:
    """Convert big-endian MSB/LSB bytes into a signed two's-complement 16-bit integer."""
    try:
        raw = ((int(msb) & 0xFF) << 8) | (int(lsb) & 0xFF)
        return raw - 0x10000 if (raw & 0x8000) else raw
    except (TypeError, ValueError):
        return 0


def parse_i2c_address(addr: str | int) -> int:
    """Normalize a hex string (e.g. '0x68') or integer into a 7-bit I2C integer address."""
    if isinstance(addr, bool):
        raise ValueError("I2C address cannot be a boolean")
    if isinstance(addr, int):
        parsed = addr
    elif isinstance(addr, str):
        parsed = int(addr.strip(), 0)
    else:
        raise TypeError(f"Unsupported I2C address type: {type(addr).__name__}")
    if not 0 <= parsed <= 0x7F:
        raise ValueError(f"I2C address out of 7-bit range (0x00..0x7F): {parsed:#x}")
    return parsed


class SMBusI2CBus:
    """Lazy wrapper around `smbus2.SMBus` that stays import-safe on non-Linux hosts."""

    def __init__(self, bus_num: int = 1) -> None:
        self._bus_num = bus_num
        self._bus: Any | None = None
        self.open()

    def open(self) -> None:
        """Open the Linux I2C device node via `smbus2`, failing with SensorIOError if absent."""
        if self._bus is not None:
            return
        try:
            import smbus2  # type: ignore[import-not-found]
        except ImportError as exc:
            raise SensorIOError(
                "smbus2 is required for hardware I2C access (install on Raspberry Pi 4)."
            ) from exc
        try:
            self._bus = smbus2.SMBus(self._bus_num)
        except Exception as exc:
            raise SensorIOError(
                f"Failed to open I2C bus {self._bus_num}: {exc}"
            ) from exc

    def _require_bus(self) -> Any:
        if self._bus is None:
            self.open()
        return self._bus

    def read_byte_data(self, addr: int, reg: int) -> int:
        for attempt in range(2):
            try:
                return int(self._require_bus().read_byte_data(addr, reg))
            except SensorIOError:
                raise
            except Exception as exc:
                if attempt == 0 and isinstance(exc, OSError):
                    time.sleep(0.005)
                    continue
                raise SensorIOError(
                    f"I2C read_byte_data failed (addr={addr:#x}, reg={reg:#x}): {exc}"
                ) from exc
        raise SensorIOError(f"I2C read_byte_data exhausted retries (addr={addr:#x}, reg={reg:#x})")

    def read_word_data(self, addr: int, reg: int) -> int:
        for attempt in range(2):
            try:
                return int(self._require_bus().read_word_data(addr, reg))
            except SensorIOError:
                raise
            except Exception as exc:
                if attempt == 0 and isinstance(exc, OSError):
                    time.sleep(0.005)
                    continue
                raise SensorIOError(
                    f"I2C read_word_data failed (addr={addr:#x}, reg={reg:#x}): {exc}"
                ) from exc
        raise SensorIOError(f"I2C read_word_data exhausted retries (addr={addr:#x}, reg={reg:#x})")

    def write_byte_data(self, addr: int, reg: int, val: int) -> None:
        for attempt in range(2):
            try:
                self._require_bus().write_byte_data(addr, reg, val & 0xFF)
                return
            except SensorIOError:
                raise
            except Exception as exc:
                if attempt == 0 and isinstance(exc, OSError):
                    time.sleep(0.005)
                    continue
                raise SensorIOError(
                    f"I2C write_byte_data failed (addr={addr:#x}, reg={reg:#x}): {exc}"
                ) from exc

    def read_i2c_block_data(self, addr: int, reg: int, length: int) -> list[int]:
        for attempt in range(2):
            try:
                data = self._require_bus().read_i2c_block_data(addr, reg, length)
                return [int(b) & 0xFF for b in data]
            except SensorIOError:
                raise
            except Exception as exc:
                if attempt == 0 and isinstance(exc, OSError):
                    time.sleep(0.005)
                    continue
                raise SensorIOError(
                    f"I2C read_i2c_block_data failed (addr={addr:#x}, reg={reg:#x}): {exc}"
                ) from exc
        raise SensorIOError(
            f"I2C read_i2c_block_data exhausted retries (addr={addr:#x}, reg={reg:#x})"
        )

    def read_fifo_block(self, addr: int, reg: int, length: int) -> list[int]:
        """Read a FIFO register once. It moves on with every byte, so a blind retry misaligns it."""
        try:
            data = self._require_bus().read_i2c_block_data(addr, reg, length)
            return [int(b) & 0xFF for b in data]
        except SensorIOError:
            raise
        except Exception as exc:
            raise SensorIOError(
                f"I2C read_fifo_block failed (addr={addr:#x}, reg={reg:#x}): {exc}"
            ) from exc

    def write_i2c_block_data(self, addr: int, reg: int, data: list[int]) -> None:
        for attempt in range(2):
            try:
                self._require_bus().write_i2c_block_data(addr, reg, [int(b) & 0xFF for b in data])
                return
            except SensorIOError:
                raise
            except Exception as exc:
                if attempt == 0 and isinstance(exc, OSError):
                    time.sleep(0.005)
                    continue
                raise SensorIOError(
                    f"I2C write_i2c_block_data failed (addr={addr:#x}, reg={reg:#x}): {exc}"
                ) from exc

    def close(self) -> None:
        if self._bus is not None:
            try:
                self._bus.close()
            finally:
                self._bus = None


class BaseI2CSensorDriver(SensorInterface):
    """Base implementation handling shared I2C bus lifecycle and health checks."""

    def __init__(
        self,
        *,
        name: str,
        sensor_type: SensorType,
        address: int | str,
        bus_num: int = 1,
        bus_factory: Callable[[int], I2CBus] | None = None,
    ) -> None:
        self._name = name
        self._sensor_type = sensor_type
        self._address = parse_i2c_address(address)
        self._bus_num = bus_num
        self._bus_factory = bus_factory
        self._bus: I2CBus | None = None
        self._connected = False

    @property
    def name(self) -> str:
        return self._name

    @property
    def sensor_type(self) -> SensorType:
        return self._sensor_type

    @property
    def address(self) -> int:
        return self._address

    @property
    def is_mock(self) -> bool:
        return False

    @property
    def is_connected(self) -> bool:
        return self._connected

    def _open_bus(self) -> I2CBus:
        if self._bus is not None:
            return self._bus
        factory = self._bus_factory or SMBusI2CBus
        self._bus = factory(self._bus_num)
        return self._bus

    def _require_bus(self) -> I2CBus:
        if not self._connected or self._bus is None:
            raise SensorIOError(f"{self._name} is not connected; call connect() first.")
        return self._bus

    def _configure_device(self, bus: I2CBus) -> None:
        """Verify device identity and write initialization registers."""

    def _probe_device(self, bus: I2CBus) -> bool:
        """Lightweight liveness check run while connected."""
        return True

    def connect(self) -> None:
        bus = self._open_bus()
        try:
            self._configure_device(bus)
        except Exception as exc:
            self.disconnect()
            if isinstance(exc, SensorIOError):
                raise
            raise SensorIOError(f"Failed to initialize {self._name}: {exc}") from exc
        self._connected = True

    def disconnect(self) -> None:
        self._connected = False
        if self._bus is not None:
            try:
                self._bus.close()
            finally:
                self._bus = None

    def health_check(self) -> bool:
        if not self._connected or self._bus is None:
            return False
        try:
            return bool(self._probe_device(self._bus))
        except Exception:
            return False
