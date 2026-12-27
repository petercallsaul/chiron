"""Privacy-safe structured JSONL event logging and console logging utilities for Chiron."""

from __future__ import annotations

import json
import logging
import threading
from datetime import datetime
from enum import Enum
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from chiron.core.schemas import MockProfile, SensorSample, utc_now

_FORBIDDEN_PRIVACY_KEYS = frozenset(
    {"frame_rgb", "raw_frame", "video_bytes", "bgr_frame", "image_bytes", "frame_bytes"}
)


def _sanitize_value(value: Any) -> Any:
    """Recursively strip forbidden video/image keys and normalize JSON types."""
    if isinstance(value, dict):
        return {
            str(k): _sanitize_value(v)
            for k, v in value.items()
            if str(k) not in _FORBIDDEN_PRIVACY_KEYS
        }
    if isinstance(value, (list, tuple)):
        return [_sanitize_value(item) for item in value]
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, Path):
        return str(value)
    return value


class _JsonLogFormatter(logging.Formatter):
    """Formats standard Python log records as single-line privacy-filtered JSON."""

    def format(self, record: logging.LogRecord) -> str:
        payload = {
            "timestamp_utc": utc_now().isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "event_type": "runtime_log",
            "message": record.getMessage(),
        }
        return json.dumps(payload, separators=(",", ":"))


def configure_logging(
    log_path: Path | None = None,
    level: int = logging.INFO,
) -> logging.Logger:
    """Configure the root `chiron` logger with console output and optional JSON file sink."""
    logger = logging.getLogger("chiron")
    logger.setLevel(level)
    logger.propagate = False

    for handler in list(logger.handlers):
        handler.close()
        logger.removeHandler(handler)

    console = logging.StreamHandler()
    console.setLevel(level)
    console.setFormatter(
        logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")
    )
    logger.addHandler(console)

    if log_path is not None:
        log_path.parent.mkdir(parents=True, exist_ok=True)
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=2_000_000,
            backupCount=3,
            encoding="utf-8",
            delay=True,
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(_JsonLogFormatter())
        logger.addHandler(file_handler)

    return logger


class AssessmentLogger:
    """Append-only JSONL audit logger that guarantees raw video frames are never written."""

    def __init__(self, log_path: Path) -> None:
        self._log_path = log_path
        self._log_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    @property
    def log_path(self) -> Path:
        return self._log_path

    def _write_record(self, record: dict[str, Any]) -> None:
        sanitized = _sanitize_value(record)
        line = json.dumps(sanitized, separators=(",", ":"))
        with self._lock:
            try:
                with self._log_path.open("a", encoding="utf-8") as handle:
                    handle.write(line + "\n")
            except OSError as exc:
                logging.getLogger("chiron").warning(
                    "AssessmentLogger write failed for %s: %s", self._log_path, exc
                )

    def log_sensor_sample(
        self,
        sample: SensorSample,
        profile: MockProfile | None = None,
    ) -> None:
        """Record extracted numerical sensor features (never video frames)."""
        self._write_record(
            {
                "timestamp_utc": sample.timestamp_utc.isoformat(),
                "event_type": "sensor_sample",
                "sensor_type": sample.sensor_type.value,
                "values": sample.values,
                "quality_ok": sample.quality_ok,
                "source": sample.source,
                "profile": profile.value if profile is not None else None,
            }
        )

    def log_calibration_event(
        self,
        reference_device: str,
        offsets: dict[str, Any],
    ) -> None:
        """Record completion of a reference-device sensor calibration run."""
        self._write_record(
            {
                "timestamp_utc": utc_now().isoformat(),
                "event_type": "calibration_saved",
                "reference_device": reference_device,
                "offsets": offsets,
            }
        )

    def log_assessment_event(
        self,
        session_id: str,
        stage: str,
        details: dict[str, Any] | None = None,
    ) -> None:
        """Record stage transitions and summary metadata for a screening session."""
        self._write_record(
            {
                "timestamp_utc": utc_now().isoformat(),
                "event_type": "assessment_event",
                "session_id": session_id,
                "stage": stage,
                "details": details or {},
            }
        )
