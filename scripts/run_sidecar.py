"""Chiron Python sidecar runtime runner for Raspberry Pi 4 and PC."""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

import uvicorn

from chiron.api.server import create_app

LOGGER = logging.getLogger("chiron.sidecar")


def build_arg_parser() -> argparse.ArgumentParser:
    """Build command-line parser for sidecar runner."""
    default_mode = (os.getenv("CHIRON_MODE") or "mock").strip() or "mock"
    default_host = (
        os.getenv("CHIRON_API_HOST") or os.getenv("CHIRON_HOST") or "127.0.0.1"
    ).strip() or "127.0.0.1"
    raw_port = (
        os.getenv("CHIRON_API_PORT") or os.getenv("CHIRON_PORT") or "8765"
    ).strip() or "8765"

    parser = argparse.ArgumentParser(description="Chiron Pre-Op Screening Sidecar Engine")
    parser.add_argument(
        "--mode",
        choices=["hardware", "mock", "hybrid"],
        default=default_mode,
        help=(
            "Sensor & camera execution mode: 'hardware', "
            "'hybrid' (webcam + mock sensors), or 'mock'"
        ),
    )
    parser.add_argument(
        "--camera-mode",
        choices=["mock", "opencv", "picamera2", "auto"],
        default=None,
        help="Optional explicit camera backend override",
    )
    parser.add_argument(
        "--sensor-mode",
        choices=["mock", "hardware"],
        default=None,
        help="Optional explicit wristband sensor backend override",
    )
    parser.add_argument(
        "--host",
        default=default_host,
        help="Host interface to bind HTTP/WebSocket sidecar server (default: 127.0.0.1)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=int(raw_port),
        help="Port to bind sidecar server (default: 8765)",
    )
    parser.add_argument(
        "--db-path",
        type=Path,
        default=None,
        help="Path to SQLite offline queue database file (default: ./chiron_local.db)",
    )
    parser.add_argument(
        "--config-dir",
        type=Path,
        default=None,
        help="Directory containing config YAML files (default: ./config)",
    )
    parser.add_argument(
        "--log-level",
        default="INFO",
        choices=["DEBUG", "INFO", "WARNING", "ERROR"],
        help="Logging level (default: INFO)",
    )
    return parser


def main() -> int:
    """Launch FastAPI app under Uvicorn."""
    parser = build_arg_parser()
    args = parser.parse_args()

    logging.basicConfig(
        level=getattr(logging, args.log_level),
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    LOGGER.info(
        "Starting Chiron sidecar server in mode='%s' on %s:%d",
        args.mode,
        args.host,
        args.port,
    )

    app = create_app(
        config_dir=args.config_dir,
        db_path=args.db_path,
        mode=args.mode,
        camera_mode=args.camera_mode,
        sensor_mode=args.sensor_mode,
    )

    uvicorn.run(app, host=args.host, port=args.port, log_level=args.log_level.lower())
    return 0


if __name__ == "__main__":
    sys.exit(main())
