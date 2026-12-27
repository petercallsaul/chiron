"""CLI entrypoint for calibrating Chiron wearable sensors against reference devices."""

from __future__ import annotations

import argparse
from pathlib import Path

from chiron.core.config_loader import load_hardware_pins_config
from chiron.core.logging_utils import AssessmentLogger, configure_logging
from chiron.sensors.calibration import run_calibration_session


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Calibrate Chiron wrist sensors against a clinical reference device."
    )
    parser.add_argument("--mode", choices=["mock", "hardware"], default="mock")
    parser.add_argument("--reference-device", default="Fluke ProSim 8 / Mock Reference")
    parser.add_argument("--ref-hr", type=float, default=72.0)
    parser.add_argument("--ref-spo2", type=float, default=98.0)
    parser.add_argument("--ref-temp", type=float, default=36.5)
    parser.add_argument("--ref-ecg", type=float, default=0.0)
    parser.add_argument("--samples", type=int, default=15)
    parser.add_argument("--output-config", type=Path, default=None)
    parser.add_argument("--report", type=Path, default=None)
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Compute calibration offsets without writing configuration to disk.",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    repo_root = Path(__file__).resolve().parents[1]
    configure_logging()
    pins = load_hardware_pins_config(repo_root / "config" / "hardware_pins.yaml")
    event_logger = AssessmentLogger(repo_root / "logs" / "chiron_events.jsonl")

    out_config = args.output_config
    if out_config is None and args.mode == "mock":
        out_config = repo_root / "config" / "calibration_offsets_mock.json"

    report = run_calibration_session(
        mode=args.mode,
        reference_device=args.reference_device,
        ref_hr_bpm=args.ref_hr,
        ref_spo2_pct=args.ref_spo2,
        ref_skin_temp_c=args.ref_temp,
        ref_ecg_mv=args.ref_ecg,
        sample_count=args.samples,
        output_config_path=out_config,
        report_path=args.report,
        pins_config=pins,
        event_logger=event_logger,
        save_to_disk=not args.dry_run,
    )
    print(
        f"Calibration saved ({report.mode}) against '{report.reference_device}': "
        f"hr_offset={report.offsets.offsets.hr_bpm_offset:+.3f}, "
        f"spo2_offset={report.offsets.offsets.spo2_pct_offset:+.3f}, "
        f"temp_offset={report.offsets.offsets.skin_temp_c_offset:+.3f}, "
        f"ecg_offset={report.offsets.offsets.ecg_mv_offset:+.3f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
