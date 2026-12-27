"""CLI entrypoint to extract WESAD Chest-ECG + Wrist features and train binary stress classifier."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from chiron.ml.stress_pipeline import (
    STRESS_FEATURE_COLUMNS,
    load_wesad_dataset,
    train_stress_classifier,
)


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for WESAD binary stress training."""
    parser = argparse.ArgumentParser(
        description=(
            "Extract WESAD Chest-ECG (700 Hz) + Wrist BVP/TEMP/ACC features "
            "and train Leave-One-Subject-Out binary stress classifier."
        )
    )
    parser.add_argument(
        "--wesad-root",
        type=Path,
        default=Path("datasets/raw/WESAD"),
        help="Root directory containing WESAD subject folders S2/S2.pkl ... S17/S17.pkl.",
    )
    parser.add_argument(
        "--features-csv",
        type=Path,
        default=Path("datasets/processed/wesad_features.csv"),
        help="Cached WESAD ECG+wrist window features CSV (re-used if present unless --reextract).",
    )
    parser.add_argument("--window-sec", type=float, default=30.0)
    parser.add_argument("--stride-sec", type=float, default=15.0)
    parser.add_argument("--reextract", action="store_true")
    parser.add_argument("--target-accuracy", type=float, default=0.80)
    parser.add_argument("--target-fnr", type=float, default=0.10)
    parser.add_argument(
        "--no-tune",
        action="store_true",
        help="Disable candidate tree-model tuning even if LogisticRegression misses LOSO targets.",
    )
    parser.add_argument(
        "--output-model",
        type=Path,
        default=Path("models/stress_model.joblib"),
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("docs/reports/stress_model_report.md"),
    )
    parser.add_argument(
        "--smoke",
        action="store_true",
        help=(
            "Run an ephemeral synthetic pipeline smoke test (tagged synthetic_smoke_only; "
            "does NOT overwrite real models or official reports)."
        ),
    )
    return parser


def _run_smoke_check() -> int:
    rng = np.random.default_rng(19)
    rows: list[dict[str, float | int | str]] = []
    for sub_idx in range(4):
        sid = f"S_smoke_{sub_idx}"
        for label in (0, 1):
            for win_idx in range(5):
                rows.append(
                    {
                        "subject_id": sid,
                        "label": label,
                        "window_index": label * 5 + win_idx,
                        "hr_bpm_est": float(70.0 + label * 26.0 + rng.normal(0, 2.5)),
                        "hrv_sdnn_ms": float(58.0 - label * 30.0 + rng.normal(0, 4.0)),
                        "bvp_ac_rms_norm": float(0.08 - label * 0.02 + rng.normal(0, 0.005)),
                        "ecg_rms_mv": float(0.32 - label * 0.06 + abs(rng.normal(0, 0.02))),
                        "ecg_hr_bpm": float(70.0 + label * 26.0 + rng.normal(0, 2.0)),
                        "ecg_hrv_rmssd_ms": float(55.0 - label * 32.0 + rng.normal(0, 3.0)),
                        "ecg_pnn50_pct": float(26.0 - label * 20.0 + abs(rng.normal(0, 2.0))),
                        "temp_mean_c": float(36.3 - label * 0.7 + rng.normal(0, 0.1)),
                        "temp_std_c": float(0.03 + label * 0.04 + abs(rng.normal(0, 0.01))),
                        "temp_slope_c_per_s": float(-0.001 * label + rng.normal(0, 0.0005)),
                        "acc_mag_mean_g": float(1.0 + abs(rng.normal(0, 0.02))),
                        "acc_mag_std_g": float(0.02 + label * 0.04 + abs(rng.normal(0, 0.005))),
                    }
                )
    df = pd.DataFrame(
        rows,
        columns=["subject_id", "label", "window_index", *STRESS_FEATURE_COLUMNS],
    )
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        _, report = train_stress_classifier(
            df,
            output_model_path=tmp / "stress_smoke.joblib",
            report_path=tmp / "stress_smoke_report.md",
            dataset_status="synthetic_smoke_only",
        )
    print(
        f"[SMOKE ONLY - NOT REAL DATA] accuracy={report.accuracy:.4f}, "
        f"fnr={report.false_negative_rate:.4f}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Extract WESAD wrist features if needed and train binary stress model."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.smoke:
        return _run_smoke_check()

    if args.features_csv.exists() and not args.reextract:
        features_df = pd.read_csv(args.features_csv, dtype={"subject_id": str})
        missing_cols = [c for c in STRESS_FEATURE_COLUMNS if c not in features_df.columns]
        if missing_cols:
            if not args.wesad_root.exists():
                print(
                    f"ERROR: Cached {args.features_csv} lacks AD8232/ECG columns {missing_cols} "
                    f"and raw WESAD directory {args.wesad_root} is missing.",
                    file=sys.stderr,
                )
                return 2
            features_df = load_wesad_dataset(
                args.wesad_root,
                window_sec=args.window_sec,
                stride_sec=args.stride_sec,
            )
            args.features_csv.parent.mkdir(parents=True, exist_ok=True)
            features_df.to_csv(args.features_csv, index=False)
    else:
        if not args.wesad_root.exists():
            print(
                f"ERROR: Neither cached {args.features_csv} nor raw WESAD directory "
                f"{args.wesad_root} exists.\n"
                "Download WESAD (Schmidt et al., 2018; ~2.5 GB) into "
                f"{args.wesad_root} after confirming non-commercial scientific terms, "
                "then re-run this script.",
                file=sys.stderr,
            )
            return 2
        features_df = load_wesad_dataset(
            args.wesad_root,
            window_sec=args.window_sec,
            stride_sec=args.stride_sec,
        )
        args.features_csv.parent.mkdir(parents=True, exist_ok=True)
        features_df.to_csv(args.features_csv, index=False)

    bundle, report = train_stress_classifier(
        features_df,
        output_model_path=args.output_model,
        report_path=args.report,
        dataset_status="real_dataset",
        target_accuracy=args.target_accuracy,
        target_fnr=args.target_fnr,
        tune_if_below_target=not args.no_tune,
    )
    est_name = bundle.get("estimator_name", "logistic_regression")
    print(
        f"WESAD stress training finished: estimator={est_name}, "
        f"accuracy={report.accuracy * 100.0:.2f}%, "
        f"fnr={report.false_negative_rate * 100.0:.2f}%, "
        f"model={args.output_model}, report={args.report}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
