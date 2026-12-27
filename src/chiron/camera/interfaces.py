"""Abstract camera interface and canonical CameraFrame container."""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np


@dataclass(slots=True)
class CameraFrame:
    """Standard RGB frame emitted by OpenCV, PiCamera2, and MockCamera backends."""

    frame_rgb: np.ndarray
    width: int
    height: int
    timestamp_utc: datetime
    luma_mean: float
    metadata: dict[str, float | str | bool] = field(default_factory=dict)


class CameraInterface(ABC):
    """Common contract shared by physical webcams, CSI cameras, and MockCamera."""

    @property
    @abstractmethod
    def name(self) -> str:
        """Human-readable camera backend identifier."""

    @property
    @abstractmethod
    def is_mock(self) -> bool:
        """True when generating synthetic frames instead of reading a real camera."""

    @abstractmethod
    def open(self) -> None:
        """Open camera capture device or simulator."""

    @abstractmethod
    def close(self) -> None:
        """Release camera capture resources."""

    @abstractmethod
    def read_frame(self) -> CameraFrame:
        """Capture and return the next RGB CameraFrame."""

    @abstractmethod
    def health_check(self) -> bool:
        """Return True when the camera handle is open and ready."""
