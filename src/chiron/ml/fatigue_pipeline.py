"""UTA-RLDD offline C1-C3 feature extraction, subject-wise CV training, and binary fallback."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import timedelta
from pathlib import Path
from typing import Any

import cv2
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import GroupKFold, StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from chiron.camera.face_metrics import (
    LEFT_EYE_IDX,
    MOUTH_OUTER_IDX,
    RIGHT_EYE_IDX,
    FaceMeshBackend,
    MediaPipeFaceMeshBackend,
    compute_eye_aspect_ratio,
    compute_mouth_aspect_ratio,
)
from chiron.core.config_loader import ChironThresholdsConfig
from chiron.core.schemas import EyeAlertnessFeatures, utc_now
from chiron.ml.evaluation import (
    ClassificationEvaluationReport,
    evaluate_classification_metrics,
    render_evaluation_markdown,
)

FATIGUE_FEATURE_COLUMNS = (
    "ear",
    "blink_rate_bpm",
    "perclos_pct",
    "mar",
    "yawn_count",
    "head_pitch_deg",
    "chin_nose_ratio",
)
UTA_RLDD_LABEL_MAP = {0: 0, 5: 1, 10: 2}
UTA_RLDD_THREE_CLASS_NAMES = ("alert", "low_vigilance", "drowsy")
UTA_RLDD_BINARY_NAMES = ("alert", "not_alert")
_VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".avi", ".mkv"})


def eye_features_to_vector(features: EyeAlertnessFeatures) -> np.ndarray:
    """Convert EyeAlertnessFeatures into the canonical 7-element ML feature vector."""
    vals = [float(getattr(features, col)) for col in FATIGUE_FEATURE_COLUMNS]
    return np.array(vals, dtype=np.float64)


def parse_uta_rldd_video_label(video_path: Path) -> int:
    """Map official UTA-RLDD video filenames (0 / 5 / 10) to class IDs (0 / 1 / 2)."""
    stem = video_path.stem.strip()
    token = stem.split("_", 1)[0]
    if token.isdigit():
        raw_val = int(token)
        if raw_val in UTA_RLDD_LABEL_MAP:
            return UTA_RLDD_LABEL_MAP[raw_val]
    raise ValueError(
        f"Unrecognized UTA-RLDD video label in '{video_path.name}' "
        "(expected stem starting with 0, 5, or 10)"
    )


def iter_uta_rldd_videos(root_dir: Path) -> list[tuple[str, int, Path]]:
    """Discover labeled UTA-RLDD subject videos recursively as (subject_id, label, path)."""
    discovered: list[tuple[str, int, Path]] = []
    for path in sorted(root_dir.rglob("*")):
        if not path.is_file() or path.name.startswith("."):
            continue
        if path.suffix.lower() not in _VIDEO_EXTENSIONS:
            continue
        try:
            label = parse_uta_rldd_video_label(path)
        except ValueError:
            continue
        subject_id = path.parent.name
        discovered.append((subject_id, label, path))
    discovered.sort(key=lambda item: (item[0], item[1], str(item[2])))
    return discovered


def extract_features_from_frame_iter(
    frames: Iterable[tuple[int, np.ndarray]],
    thresholds: ChironThresholdsConfig,
    *,
    backend: FaceMeshBackend,
    sample_fps: float = 5.0,
    window_sec: float = 30.0,
    subject_id: str,
    label: int,
    video_name: str,
) -> list[dict[str, Any]]:
    """Extract window-aggregated C1-C3 features from an RGB frame stream (no video stored)."""
    from chiron.camera.face_metrics import EyeAlertnessTracker

    frames_per_window = max(5, int(round(sample_fps * window_sec)))
    tracker = EyeAlertnessTracker(thresholds.eye_alertness)
    rows: list[dict[str, Any]] = []
    t0 = utc_now()
    window_idx = 0
    in_window = 0
    valid_in_window = 0

    def _flush_window() -> None:
        nonlocal window_idx, in_window, valid_in_window
        if valid_in_window >= max(3, frames_per_window // 5):
            summary = tracker.summary()
            rows.append(
                {
                    "subject_id": subject_id,
                    "label": int(label),
                    "video_name": video_name,
                    "window_index": window_idx,
                    **summary.model_dump(),
                }
            )
            window_idx += 1
        tracker.reset()
        in_window = 0
        valid_in_window = 0

    for sample_idx, frame_rgb in frames:
        ts = t0 + timedelta(seconds=float(sample_idx) / max(1.0, sample_fps))
        det = backend.detect(frame_rgb)
        if det.face_detected and det.landmarks_px is not None:
            pts = det.landmarks_px
            ear = 0.5 * (
                compute_eye_aspect_ratio(pts[list(LEFT_EYE_IDX), :2])
                + compute_eye_aspect_ratio(pts[list(RIGHT_EYE_IDX), :2])
            )
            mar = compute_mouth_aspect_ratio(pts[list(MOUTH_OUTER_IDX), :2])
            tracker.update(
                ear=ear,
                mar=mar,
                head_pitch_deg=det.pitch_deg,
                chin_nose_ratio=det.chin_nose_ratio,
                timestamp_utc=ts,
                face_detected=True,
            )
            valid_in_window += 1
        in_window += 1
        if in_window >= frames_per_window:
            _flush_window()

    if in_window > 0:
        _flush_window()
    return rows


def extract_uta_rldd_video_features(
    video_path: Path,
    thresholds: ChironThresholdsConfig,
    *,
    backend: FaceMeshBackend | None = None,
    sample_fps: float = 5.0,
    window_sec: float = 30.0,
    subject_id: str | None = None,
    label: int | None = None,
) -> pd.DataFrame:
    """Decode video frames sequentially in RAM, subsample, and emit C1-C3 window features."""
    resolved_label = parse_uta_rldd_video_label(video_path) if label is None else int(label)
    resolved_subject = subject_id or video_path.parent.name
    own_backend = backend is None
    active_backend = backend or MediaPipeFaceMeshBackend(
        min_detection_confidence=thresholds.quality_gate.min_face_confidence
    )

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        if own_backend:
            active_backend.close()
        raise RuntimeError(f"Could not open UTA-RLDD video: {video_path}")

    src_fps = float(cap.get(cv2.CAP_PROP_FPS) or 30.0)
    if src_fps <= 0.0:
        src_fps = 30.0
    stride = max(1, int(round(src_fps / max(0.5, sample_fps))))

    def _frame_generator() -> Iterable[tuple[int, np.ndarray]]:
        raw_idx = 0
        kept_idx = 0
        while True:
            ok, frame_bgr = cap.read()
            if not ok or frame_bgr is None:
                break
            if raw_idx % stride == 0:
                yield kept_idx, cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2RGB)
                kept_idx += 1
            raw_idx += 1

    try:
        rows = extract_features_from_frame_iter(
            _frame_generator(),
            thresholds,
            backend=active_backend,
            sample_fps=sample_fps,
            window_sec=window_sec,
            subject_id=resolved_subject,
            label=resolved_label,
            video_name=video_path.name,
        )
    finally:
        cap.release()
        if own_backend:
            active_backend.close()

    return pd.DataFrame(rows)


def _make_fatigue_estimator() -> Pipeline:
    return Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                RandomForestClassifier(
                    n_estimators=100,
                    max_depth=6,
                    class_weight="balanced",
                    random_state=42,
                ),
            ),
        ]
    )


def _run_grouped_cv(
    x_mat: np.ndarray,
    y_vec: np.ndarray,
    groups: np.ndarray,
    class_names: tuple[str, ...],
    *,
    dataset_status: str,
    notes: list[str],
) -> ClassificationEvaluationReport:
    unique_groups = int(len(np.unique(groups)))
    n_splits = min(5, max(2, unique_groups))
    try:
        splitter = StratifiedGroupKFold(n_splits=n_splits)
        splits = list(splitter.split(x_mat, y_vec, groups))
        cv_name = f"StratifiedGroupKFold ({n_splits}-fold, {unique_groups} subjects)"
    except ValueError:
        splitter = GroupKFold(n_splits=n_splits)
        splits = list(splitter.split(x_mat, y_vec, groups))
        cv_name = f"GroupKFold ({n_splits}-fold, {unique_groups} subjects)"

    oof_pred = np.zeros_like(y_vec)
    for train_idx, val_idx in splits:
        est = _make_fatigue_estimator()
        est.fit(x_mat[train_idx], y_vec[train_idx])
        oof_pred[val_idx] = est.predict(x_mat[val_idx])

    return evaluate_classification_metrics(
        y_vec,
        oof_pred,
        class_names=class_names,
        model_name="UTA-RLDD Fatigue Classifier",
        dataset_name="UTA-RLDD (C1-C3 Geometric Features Only)",
        dataset_status=dataset_status,
        cv_strategy=cv_name,
        num_subjects=unique_groups,
        notes=notes,
    )


def train_fatigue_classifier(
    features_df: pd.DataFrame,
    *,
    output_model_path: Path | None = None,
    report_path: Path | None = None,
    dataset_status: str = "real_dataset",
    min_three_class_accuracy: float = 0.80,
) -> tuple[dict[str, Any], ClassificationEvaluationReport]:
    """Train subject-wise fatigue model; switch to binary alert/not_alert if 3-class < 80%."""
    req_cols = (*FATIGUE_FEATURE_COLUMNS, "subject_id", "label")
    missing_cols = [c for c in req_cols if c not in features_df]
    if missing_cols:
        raise ValueError(f"Missing required fatigue dataset columns: {missing_cols}")
    if features_df["subject_id"].nunique() < 2:
        raise ValueError(
            "Need at least 2 distinct subjects for subject-independent cross-validation"
        )

    x_mat = np.nan_to_num(
        features_df[list(FATIGUE_FEATURE_COLUMNS)].to_numpy(dtype=np.float64),
        nan=0.0,
        posinf=0.0,
        neginf=0.0,
    )
    y_raw = features_df["label"].to_numpy(dtype=np.int64)
    groups = features_df["subject_id"].astype(str).to_numpy()

    unique_labels = sorted(set(int(v) for v in y_raw))
    notes = [
        "Trained exclusively on geometric C1-C3 features "
        "(EAR, blink rate, PERCLOS, MAR, yawns, head pitch, chin-nose ratio).",
        "No emotion recognition or identity embedding used; "
        "evaluation groups strictly by subject_id.",
    ]

    mode = "three_class"
    active_class_names: tuple[str, ...] = UTA_RLDD_THREE_CLASS_NAMES
    y_target = y_raw

    if len(unique_labels) <= 2:
        mode = "binary_fallback"
        active_class_names = UTA_RLDD_BINARY_NAMES
        y_target = np.where(y_raw > 0, 1, 0)
        report = _run_grouped_cv(
            x_mat, y_target, groups, active_class_names, dataset_status=dataset_status, notes=notes
        )
    else:
        three_report = _run_grouped_cv(
            x_mat,
            y_raw,
            groups,
            UTA_RLDD_THREE_CLASS_NAMES,
            dataset_status=dataset_status,
            notes=notes,
        )
        if three_report.accuracy >= min_three_class_accuracy:
            report = three_report
        else:
            mode = "binary_fallback"
            active_class_names = UTA_RLDD_BINARY_NAMES
            y_target = np.where(y_raw > 0, 1, 0)
            fallback_notes = notes + [
                f"3-class CV accuracy ({three_report.accuracy:.2%}) fell below "
                f"{min_three_class_accuracy:.0%}; activated binary alert vs not_alert fallback."
            ]
            report = _run_grouped_cv(
                x_mat,
                y_target,
                groups,
                active_class_names,
                dataset_status=dataset_status,
                notes=fallback_notes,
            )

    final_model = _make_fatigue_estimator()
    final_model.fit(x_mat, y_target)

    bundle: dict[str, Any] = {
        "model": final_model,
        "mode": mode,
        "feature_names": list(FATIGUE_FEATURE_COLUMNS),
        "class_names": list(active_class_names),
        "dataset_status": dataset_status,
    }
    if output_model_path is not None:
        output_model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, output_model_path, compress=3)
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_evaluation_markdown(report), encoding="utf-8")

    return bundle, report
