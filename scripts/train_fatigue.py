"""CLI entrypoint to train and evaluate the Chiron UTA-RLDD fatigue classifier."""

from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from chiron.ml.fatigue_pipeline import FATIGUE_FEATURE_COLUMNS, train_fatigue_classifier


def build_parser() -> argparse.ArgumentParser:
    """Create CLI parser for fatigue model training."""
    parser = argparse.ArgumentParser(
        description=(
            "Train subject-wise fatigue classifier from Colab-extracted UTA-RLDD "
            "C1-C3 CSV features (auto-falls back to binary if 3-class < 80%%)."
        )
    )
    parser.add_argument(
        "--features-csv",
        type=Path,
        default=Path("datasets/processed/uta_rldd_features.csv"),
        help="Path to Colab-extracted UTA-RLDD C1-C3 feature CSV.",
    )
    parser.add_argument(
        "--output-model",
        type=Path,
        default=Path("models/fatigue_model.joblib"),
        help="Destination path for trained .joblib fatigue model artifact.",
    )
    parser.add_argument(
        "--report",
        type=Path,
        default=Path("docs/reports/fatigue_model_report.md"),
        help="Destination Markdown report path.",
    )
    parser.add_argument(
        "--min-three-class-acc",
        type=float,
        default=0.80,
        help="Minimum subject-wise 3-class accuracy before binary fallback.",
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


def _run_smoke_check(min_three_class_acc: float) -> int:
    rng = np.random.default_rng(7)
    rows: list[dict[str, float | int | str]] = []
    for sub_idx in range(5):
        sid = f"smoke_sub_{sub_idx:02d}"
        for label, base_ear, base_perclos, base_pitch in (
            (0, 0.32, 3.0, 2.0),
            (1, 0.25, 16.0, 10.0),
            (2, 0.17, 36.0, 21.0),
        ):
            for _ in range(4):
                rows.append(
                    {
                        "subject_id": sid,
                        "label": label,
                        "ear": float(np.clip(base_ear + rng.normal(0, 0.015), 0.05, 0.45)),
                        "blink_rate_bpm": float(max(0.0, 14.0 + label * 6.0 + rng.normal(0, 1.5))),
                        "perclos_pct": float(
                            np.clip(base_perclos + rng.normal(0, 2.0), 0.0, 100.0)
                        ),
                        "mar": float(np.clip(0.16 + label * 0.22 + rng.normal(0, 0.02), 0.05, 1.0)),
                        "yawn_count": int(label * 2),
                        "head_pitch_deg": float(base_pitch + rng.normal(0, 1.5)),
                        "chin_nose_ratio": float(1.0 - label * 0.14 + rng.normal(0, 0.02)),
                    }
                )
    df = pd.DataFrame(rows, columns=["subject_id", "label", *FATIGUE_FEATURE_COLUMNS])
    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        bundle, report = train_fatigue_classifier(
            df,
            output_model_path=tmp / "fatigue_smoke.joblib",
            report_path=tmp / "fatigue_smoke_report.md",
            dataset_status="synthetic_smoke_only",
            min_three_class_accuracy=min_three_class_acc,
        )
    print(
        f"[SMOKE ONLY - NOT REAL DATA] mode={bundle['mode']}, "
        f"accuracy={report.accuracy:.4f}, fnr={report.false_negative_rate:.4f}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Train fatigue model from CSV or execute `--smoke` pipeline check."""
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.smoke:
        return _run_smoke_check(args.min_three_class_acc)

    if not args.features_csv.exists():
        print(
            f"ERROR: Feature CSV not found at {args.features_csv}.\n"
            "Run notebooks/uta_rldd_colab_extractor.ipynb in Google Colab to extract "
            "C1-C3 geometric features (< 50 MB CSV) and place it at "
            f"{args.features_csv}, then re-run this script.",
            file=sys.stderr,
        )
        return 2

    features_df = pd.read_csv(args.features_csv, dtype={"subject_id": str})
    bundle, report = train_fatigue_classifier(
        features_df,
        output_model_path=args.output_model,
        report_path=args.report,
        dataset_status="real_dataset",
        min_three_class_accuracy=args.min_three_class_acc,
    )
    print(
        f"Fatigue training finished: mode={bundle['mode']}, "
        f"accuracy={report.accuracy * 100.0:.2f}%, fnr={report.false_negative_rate * 100.0:.2f}%, "
        f"model={args.output_model}, report={args.report}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
