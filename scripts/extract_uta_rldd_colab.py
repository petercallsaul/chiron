"""Offline / Google Colab feature extractor for UTA-RLDD (no video stored).

Subsamples UTA-RLDD subject videos at 5 fps into 30 s windows, extracts only
C1-C3 geometric eye/mouth/head-pose features, and appends rows to CSV with
resume support so interrupted Google Colab sessions continue cleanly.
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
from pathlib import Path

import pandas as pd

from chiron.camera.face_metrics import FaceMeshBackend, MediaPipeFaceMeshBackend
from chiron.core.config_loader import ChironThresholdsConfig, load_thresholds_config
from chiron.ml.fatigue_pipeline import extract_uta_rldd_video_features, iter_uta_rldd_videos


def build_parser() -> argparse.ArgumentParser:
    """Create CLI argument parser for UTA-RLDD C1-C3 feature extraction."""
    parser = argparse.ArgumentParser(
        description=(
            "Extract compact C1-C3 eye/mouth/head-pose features from UTA-RLDD "
            "videos into a CSV with resume support (no raw video stored)."
        )
    )
    parser.add_argument(
        "--input-root",
        type=Path,
        default=Path("datasets/raw/UTA-RLDD"),
        help="Root directory containing UTA-RLDD subject folders (e.g. Fold1_part1/01/0.mp4).",
    )
    parser.add_argument(
        "--output-csv",
        type=Path,
        default=Path("datasets/processed/uta_rldd_features.csv"),
        help="Destination CSV path for extracted window features (< 50 MB).",
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Path to chiron_thresholds.yaml (defaults to repo config/chiron_thresholds.yaml).",
    )
    parser.add_argument(
        "--face-landmarker-model",
        type=Path,
        default=None,
        help="Optional path to MediaPipe face_landmarker.task (needed for mediapipe>=1.2 Tasks).",
    )
    parser.add_argument("--sample-fps", type=float, default=5.0)
    parser.add_argument("--window-sec", type=float, default=30.0)
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        help="Optional maximum number of newly processed videos (useful for batched Colab runs).",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Ignore any existing output CSV and re-extract from scratch.",
    )
    parser.add_argument(
        "--retry-failed",
        action="store_true",
        help="Retry videos previously marked as empty/failed in the companion attempted log.",
    )
    return parser


def _attempted_manifest_path(output_csv: Path) -> Path:
    return output_csv.with_name(f"{output_csv.name}.attempted.csv")


def _load_completed_keys(
    output_csv: Path,
    *,
    retry_failed: bool = False,
) -> set[tuple[str, int, str]]:
    keys: set[tuple[str, int, str]] = set()
    if output_csv.exists() and output_csv.stat().st_size > 0:
        existing = pd.read_csv(
            output_csv,
            usecols=["subject_id", "label", "video_name"],
            dtype={"subject_id": str, "video_name": str},
            on_bad_lines="skip",
        ).dropna(subset=["subject_id", "label", "video_name"])
        for row in existing.itertuples(index=False):
            try:
                keys.add((str(row.subject_id), int(float(row.label)), str(row.video_name)))
            except (TypeError, ValueError):
                continue

    manifest_path = _attempted_manifest_path(output_csv)
    if not retry_failed and manifest_path.exists() and manifest_path.stat().st_size > 0:
        attempted = pd.read_csv(
            manifest_path,
            usecols=["subject_id", "label", "video_name"],
            dtype={"subject_id": str, "video_name": str},
            on_bad_lines="skip",
        ).dropna(subset=["subject_id", "label", "video_name"])
        for row in attempted.itertuples(index=False):
            try:
                keys.add((str(row.subject_id), int(float(row.label)), str(row.video_name)))
            except (TypeError, ValueError):
                continue
    return keys


def _record_attempt(
    manifest_path: Path,
    subject_id: str,
    label: int,
    video_name: str,
    status: str,
    rows: int,
) -> None:
    write_header = not manifest_path.exists() or manifest_path.stat().st_size == 0
    pd.DataFrame(
        [
            {
                "subject_id": str(subject_id),
                "label": int(label),
                "video_name": str(video_name),
                "status": status,
                "rows": int(rows),
            }
        ]
    ).to_csv(manifest_path, mode="a", header=write_header, index=False)


def extract_uta_rldd_directory(
    input_root: Path,
    output_csv: Path,
    thresholds: ChironThresholdsConfig,
    *,
    face_landmarker_model: Path | None = None,
    backend_factory: Callable[[], FaceMeshBackend] | None = None,
    sample_fps: float = 5.0,
    window_sec: float = 30.0,
    limit: int | None = None,
    overwrite: bool = False,
    retry_failed: bool = False,
) -> tuple[int, int, int]:
    """Scan `input_root`, extract C1-C3 windows per video, and save resume-safe CSV.

    Returns `(processed_videos, skipped_existing, total_rows_written)`.
    """
    videos = iter_uta_rldd_videos(input_root)
    if not videos:
        raise FileNotFoundError(
            f"No UTA-RLDD videos (0/5/10.*) found under {input_root}"
        )

    output_csv.parent.mkdir(parents=True, exist_ok=True)
    manifest_path = _attempted_manifest_path(output_csv)
    if overwrite:
        if output_csv.exists():
            output_csv.unlink()
        if manifest_path.exists():
            manifest_path.unlink()

    completed = (
        _load_completed_keys(output_csv, retry_failed=retry_failed) if not overwrite else set()
    )
    processed = 0
    skipped = 0
    rows_written = 0

    remaining_videos = [
        (subject_id, label, video_path)
        for subject_id, label, video_path in videos
        if (str(subject_id), int(label), video_path.name) not in completed
    ]
    skipped = len(videos) - len(remaining_videos)
    if limit is not None:
        remaining_videos = remaining_videos[: max(0, int(limit))]

    if not remaining_videos:
        return 0, skipped, 0

    backend = (
        backend_factory()
        if backend_factory is not None
        else MediaPipeFaceMeshBackend(
            model_asset_path=face_landmarker_model,
            min_detection_confidence=thresholds.quality_gate.min_face_confidence,
        )
    )
    total_to_process = len(remaining_videos)
    try:
        for idx, (subject_id, label, video_path) in enumerate(remaining_videos, start=1):
            try:
                df_vid = extract_uta_rldd_video_features(
                    video_path,
                    thresholds,
                    backend=backend,
                    sample_fps=sample_fps,
                    window_sec=window_sec,
                    subject_id=subject_id,
                    label=label,
                )
            except Exception as exc:  # noqa: BLE001
                print(
                    f"[WARN] [{idx}/{total_to_process}] Skipping unreadable video "
                    f"{video_path}: {exc}",
                    flush=True,
                )
                _record_attempt(manifest_path, subject_id, label, video_path.name, "error", 0)
                processed += 1
                continue

            if not df_vid.empty:
                write_header = not output_csv.exists() or output_csv.stat().st_size == 0
                df_vid.to_csv(output_csv, mode="a", header=write_header, index=False)
                rows_written += int(len(df_vid))
                _record_attempt(
                    manifest_path, subject_id, label, video_path.name, "ok", len(df_vid)
                )
            else:
                _record_attempt(
                    manifest_path, subject_id, label, video_path.name, "no_faces", 0
                )
            processed += 1
            print(
                f"[{idx}/{total_to_process}] subject={subject_id} label={label} "
                f"file={video_path.name} -> +{len(df_vid)} rows (total_written={rows_written})",
                flush=True,
            )
    finally:
        backend.close()

    return processed, skipped, rows_written


def main(argv: list[str] | None = None) -> int:
    """Run CLI feature extraction over a UTA-RLDD directory."""
    parser = build_parser()
    args = parser.parse_args(argv)
    repo_root = Path(__file__).resolve().parents[1]
    cfg_path = args.config or (repo_root / "config" / "chiron_thresholds.yaml")
    thresholds = load_thresholds_config(cfg_path)

    processed, skipped, rows_written = extract_uta_rldd_directory(
        args.input_root,
        args.output_csv,
        thresholds,
        face_landmarker_model=args.face_landmarker_model,
        sample_fps=args.sample_fps,
        window_sec=args.window_sec,
        limit=args.limit,
        overwrite=args.overwrite,
        retry_failed=args.retry_failed,
    )
    print(
        f"UTA-RLDD extraction complete: processed={processed} videos, "
        f"skipped={skipped} already extracted, wrote={rows_written} window rows "
        f"to {args.output_csv}."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
