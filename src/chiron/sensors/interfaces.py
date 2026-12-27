"""Abstract hardware interface for all wrist-worn Chiron sensors."""

from abc import ABC, abstractmethod

from chiron.core.schemas import SensorSample, SensorType


class SensorInterface(ABC):
    """Common contract shared by Raspberry Pi I2C drivers and PC mock sensors."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable driver name (e.g. 'MPU6050' or 'MockMPU6050')."""

    @property
    @abstractmethod
    def sensor_type(self) -> SensorType:
        """Canonical sensor category enum."""

    @property
    @abstractmethod
    def is_mock(self) -> bool:
        """True when running on synthetic simulator values instead of physical I2C."""

    @abstractmethod
    def connect(self) -> None:
        """Initialize the bus or simulator handle."""

    @abstractmethod
    def disconnect(self) -> None:
        """Release bus resources cleanly."""

    @abstractmethod
    def read_sample(self) -> SensorSample:
        """Return a single timestamped SensorSample."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True when the sensor is connected and responsive."""
