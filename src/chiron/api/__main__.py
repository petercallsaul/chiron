"""CLI entrypoint to run the Chiron FastAPI/WebSocket sidecar."""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import uvicorn

from chiron.api.server import create_app


def build_arg_parser() -> argparse.ArgumentParser:
    """Create CLI parser leaving `--mode` None unless explicitly passed."""
    parser = argparse.ArgumentParser(description="Chiron local screening sidecar server")
    parser.add_argument("--host", default=os.getenv("CHIRON_API_HOST", "127.0.0.1"))
    parser.add_argument("--port", type=int, default=int(os.getenv("CHIRON_API_PORT", "8765")))
    parser.add_argument("--mode", choices=["mock", "hardware", "hybrid"], default=None)
    parser.add_argument(
        "--camera-mode",
        choices=["mock", "opencv", "picamera2", "auto"],
        default=None,
    )
    parser.add_argument("--sensor-mode", choices=["mock", "hardware"], default=None)
    parser.add_argument("--config-dir", type=Path, default=None)
    parser.add_argument("--db-path", type=Path, default=None)
    return parser


def main() -> None:
    parser = build_arg_parser()
    args = parser.parse_args()

    app = create_app(
        config_dir=args.config_dir,
        db_path=args.db_path,
        mode=args.mode,
        camera_mode=args.camera_mode,
        sensor_mode=args.sensor_mode,
    )
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
