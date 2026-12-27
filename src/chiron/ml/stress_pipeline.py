"""WESAD Chest-ECG + Wrist BVP/TEMP/ACC feature alignment and binary stress pipeline."""

from __future__ import annotations

import pickle
from collections.abc import Callable
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from scipy.signal import find_peaks
from sklearn.base import BaseEstimator
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import LeaveOneGroupOut
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from chiron.ml.evaluation import (
    ClassificationEvaluationReport,
    evaluate_classification_metrics,
    render_evaluation_markdown,
)
from chiron.ml.tremor_fft import compute_fft_band_power

STRESS_FEATURE_COLUMNS = (
    "hr_bpm_est",
    "hrv_sdnn_ms",
    "bvp_ac_rms_norm",
    "ecg_rms_mv",
    "ecg_hr_bpm",
    "ecg_hrv_rmssd_ms",
    "ecg_pnn50_pct",
    "temp_mean_c",
    "temp_std_c",
    "temp_slope_c_per_s",
    "acc_mag_mean_g",
    "acc_mag_std_g",
)

# WESAD sampling rates (RespiBAN Chest ECG 700 Hz + Empatica E4 Wrist BVP/TEMP/ACC) vs Chiron
WESAD_RATES_HZ = {"BVP": 64.0, "ECG": 700.0, "TEMP": 4.0, "ACC": 32.0, "LABEL": 700.0}
CHIRON_WRIST_RATES_HZ = {"BVP": 100.0, "ECG": 125.0, "TEMP": 5.0, "ACC": 100.0}
# 1=Baseline, 3=Amusement -> non_stress(0); 2 -> stress(1)
WESAD_LABEL_TO_BINARY = {1: 0, 3: 0, 2: 1}


def _linear_slope(values: np.ndarray, sample_rate_hz: float) -> float:
    if len(values) < 2 or sample_rate_hz <= 0.0:
        return 0.0
    t_sec = np.arange(len(values), dtype=np.float64) / float(sample_rate_hz)
    if float(np.std(values)) <= 1e-12:
        return 0.0
    slope, _ = np.polyfit(t_sec, values, 1)
    return float(slope)


def _extract_ecg_metrics(
    ecg_mv: np.ndarray, ecg_fs_hz: float
) -> tuple[float, float, float, float, float]:
    """Extract rate-invariant cardiac HRV & QRS metrics from single-lead ECG (mV)."""
    if len(ecg_mv) < max(8, int(round(max(1.0, ecg_fs_hz) * 1.5))) or ecg_fs_hz <= 0.0:
        return 0.0, 72.0, 48.0, 15.0, 0.0
    centered = ecg_mv - float(np.median(ecg_mv))
    ecg_rms_mv = float(np.std(centered))
    if ecg_rms_mv <= 1e-5:
        return 0.0, 72.0, 48.0, 15.0, 0.0

    # Normalize polarity using strongest peak excursion so inverted leads still work.
    pos_peak = float(np.percentile(centered, 99.5))
    neg_peak = float(-np.percentile(centered, 0.5))
    oriented = centered if pos_peak >= neg_peak else -centered
    max_amp = float(np.max(oriented))
    min_rr_samples = max(2, int(round(0.30 * ecg_fs_hz)))
    prom = max(0.25 * max_amp, 1.2 * ecg_rms_mv)
    r_peaks, _ = find_peaks(oriented, distance=min_rr_samples, prominence=prom)
    if len(r_peaks) < 3:
        r_peaks, _ = find_peaks(oriented, distance=min_rr_samples, height=0.40 * max_amp)
    if len(r_peaks) < 3:
        return ecg_rms_mv, 72.0, 48.0, 15.0, 0.0

    rr_ms = (np.diff(r_peaks) / float(ecg_fs_hz)) * 1000.0
    valid_rr = rr_ms[(rr_ms >= 300.0) & (rr_ms <= 2000.0)]
    if len(valid_rr) < 2:
        return ecg_rms_mv, 72.0, 48.0, 15.0, 0.0

    ecg_hr_bpm = float(np.clip(60000.0 / float(np.mean(valid_rr)), 35.0, 210.0))
    ecg_sdnn_ms = float(np.clip(np.std(valid_rr), 0.0, 400.0))
    rr_diffs = np.diff(valid_rr)
    ecg_rmssd_ms = float(np.clip(np.sqrt(np.mean(rr_diffs ** 2)), 0.0, 300.0))
    ecg_pnn50_pct = float(np.clip(100.0 * np.mean(np.abs(rr_diffs) > 50.0), 0.0, 100.0))
    return ecg_rms_mv, ecg_hr_bpm, ecg_rmssd_ms, ecg_pnn50_pct, ecg_sdnn_ms


def extract_stress_window_features(
    *,
    bvp_or_ir: np.ndarray,
    bvp_fs_hz: float,
    ecg_mv: np.ndarray,
    ecg_fs_hz: float,
    temp_c: np.ndarray,
    temp_fs_hz: float,
    acc_g: np.ndarray,
    acc_fs_hz: float,
) -> np.ndarray:
    """Extract 12 sample-rate-invariant ECG + BVP + TEMP + ACC features across WESAD & Chiron."""
    bvp = np.asarray(bvp_or_ir, dtype=np.float64).ravel()
    ecg = np.asarray(ecg_mv, dtype=np.float64).ravel()
    temp = np.asarray(temp_c, dtype=np.float64).ravel()
    acc = np.asarray(acc_g, dtype=np.float64)
    if acc.ndim == 1:
        acc = acc[:, np.newaxis]

    # BVP / PPG heart rate & SDNN fallback
    _, _, dom_freq_hz = compute_fft_band_power(
        bvp,
        sample_rate_hz=bvp_fs_hz,
        band_hz=(0.6, 3.5),
        reference_full_scale_power=1.0,
    )
    hr_bpm_est = float(np.clip(dom_freq_hz * 60.0, 35.0, 210.0)) if dom_freq_hz > 0.0 else 70.0
    bvp_std = float(np.std(bvp)) if len(bvp) else 0.0
    bvp_scale = float(abs(np.mean(bvp)) + bvp_std) if len(bvp) else 1.0
    bvp_ac_rms_norm = bvp_std / max(1e-6, bvp_scale)

    min_beat_dist = max(2, int(round(0.35 * bvp_fs_hz)))
    hrv_sdnn_ms = 0.0
    if len(bvp) > min_beat_dist * 3 and bvp_std > 1e-6:
        bvp_peaks, _ = find_peaks(
            bvp - np.mean(bvp),
            distance=min_beat_dist,
            prominence=0.25 * bvp_std,
        )
        if len(bvp_peaks) >= 3:
            ibis_ms = (np.diff(bvp_peaks) / float(bvp_fs_hz)) * 1000.0
            hrv_sdnn_ms = float(np.clip(np.std(ibis_ms), 0.0, 400.0))

    # Single-lead ECG QRS / HRV (AD8232 on Chiron, RespiBAN chest ECG on WESAD)
    ecg_rms_mv, ecg_hr_bpm, ecg_rmssd_ms, ecg_pnn50_pct, ecg_sdnn_ms = _extract_ecg_metrics(
        ecg, ecg_fs_hz
    )
    if ecg_sdnn_ms > 0.0:
        hrv_sdnn_ms = ecg_sdnn_ms

    # Skin temperature
    temp_mean = float(np.mean(temp)) if len(temp) else 0.0
    temp_std = float(np.std(temp)) if len(temp) else 0.0
    temp_slope = _linear_slope(temp, temp_fs_hz)

    # Accelerometer magnitude in g (Empatica E4 counts scaled /64 before calling)
    acc_mag = np.linalg.norm(acc, axis=1) if len(acc) else np.zeros(1, dtype=np.float64)
    acc_mag_mean = float(np.mean(acc_mag))
    acc_mag_std = float(np.std(acc_mag))

    return np.array(
        [
            hr_bpm_est,
            hrv_sdnn_ms,
            bvp_ac_rms_norm,
            ecg_rms_mv,
            ecg_hr_bpm,
            ecg_rmssd_ms,
            ecg_pnn50_pct,
            temp_mean,
            temp_std,
            temp_slope,
            acc_mag_mean,
            acc_mag_std,
        ],
        dtype=np.float64,
    )


def load_wesad_subject_features(
    pkl_path: Path,
    *,
    subject_id: str | None = None,
    window_sec: float = 30.0,
    stride_sec: float = 15.0,
    min_label_purity: float = 0.80,
) -> pd.DataFrame:
    """Extract Chest-ECG + Wrist BVP/TEMP/ACC 30 s feature windows from WESAD `SX.pkl`."""
    if not pkl_path.exists():
        raise FileNotFoundError(f"WESAD subject file not found: {pkl_path}")
    with pkl_path.open("rb") as handle:
        raw = pickle.load(handle, encoding="latin1")  # noqa: S301

    sid = subject_id or str(raw.get("subject", pkl_path.stem))
    wrist = raw["signal"]["wrist"]
    chest = raw["signal"]["chest"]
    bvp = np.asarray(wrist["BVP"], dtype=np.float64).ravel()
    ecg = np.asarray(chest["ECG"], dtype=np.float64).ravel()
    temp = np.asarray(wrist["TEMP"], dtype=np.float64).ravel()
    acc_g = np.asarray(wrist["ACC"], dtype=np.float64) / 64.0  # Empatica E4 uses 1/64 g per LSB
    labels_700 = np.asarray(raw["label"], dtype=np.int64).ravel()

    total_sec = min(
        len(bvp) / WESAD_RATES_HZ["BVP"],
        len(ecg) / WESAD_RATES_HZ["ECG"],
        len(temp) / WESAD_RATES_HZ["TEMP"],
        len(acc_g) / WESAD_RATES_HZ["ACC"],
        len(labels_700) / WESAD_RATES_HZ["LABEL"],
    )

    rows: list[dict[str, Any]] = []
    start_sec = 0.0
    win_idx = 0
    while start_sec + window_sec <= total_sec + 1e-6:
        end_sec = start_sec + window_sec
        l_start = int(round(start_sec * WESAD_RATES_HZ["LABEL"]))
        l_end = int(round(end_sec * WESAD_RATES_HZ["LABEL"]))
        lbl_slice = labels_700[l_start:l_end]

        valid_mask = np.isin(lbl_slice, list(WESAD_LABEL_TO_BINARY.keys()))
        if len(lbl_slice) > 0 and float(np.mean(valid_mask)) >= min_label_purity:
            mapped = np.array([WESAD_LABEL_TO_BINARY[int(v)] for v in lbl_slice[valid_mask]])
            frac_stress = float(np.mean(mapped == 1))
            if frac_stress >= min_label_purity or (1.0 - frac_stress) >= min_label_purity:
                binary_label = 1 if frac_stress >= 0.5 else 0
                b0, b1 = int(round(start_sec * 64.0)), int(round(end_sec * 64.0))
                c0, c1 = int(round(start_sec * 700.0)), int(round(end_sec * 700.0))
                t0, t1 = int(round(start_sec * 4.0)), int(round(end_sec * 4.0))
                a0, a1 = int(round(start_sec * 32.0)), int(round(end_sec * 32.0))

                feats = extract_stress_window_features(
                    bvp_or_ir=bvp[b0:b1],
                    bvp_fs_hz=64.0,
                    ecg_mv=ecg[c0:c1],
                    ecg_fs_hz=700.0,
                    temp_c=temp[t0:t1],
                    temp_fs_hz=4.0,
                    acc_g=acc_g[a0:a1],
                    acc_fs_hz=32.0,
                )
                row: dict[str, Any] = {
                    "subject_id": sid,
                    "label": binary_label,
                    "window_index": win_idx,
                }
                for col, val in zip(STRESS_FEATURE_COLUMNS, feats, strict=True):
                    row[col] = round(float(val), 6)
                rows.append(row)
                win_idx += 1

        start_sec += stride_sec

    return pd.DataFrame(rows)


def load_wesad_dataset(
    wesad_root: Path,
    *,
    window_sec: float = 30.0,
    stride_sec: float = 15.0,
) -> pd.DataFrame:
    """Load and concatenate wrist features across all subject `SX.pkl` files under `wesad_root`."""
    frames: list[pd.DataFrame] = []
    for pkl_path in sorted(wesad_root.glob("S*/S*.pkl")):
        df_sub = load_wesad_subject_features(
            pkl_path, window_sec=window_sec, stride_sec=stride_sec
        )
        if not df_sub.empty:
            frames.append(df_sub)
    if not frames:
        raise FileNotFoundError(f"No valid WESAD subject S*.pkl archives found in {wesad_root}")
    return pd.concat(frames, ignore_index=True)


def _make_stress_estimator() -> Pipeline:
    return Pipeline(
        [
            ("scaler", StandardScaler()),
            (
                "clf",
                LogisticRegression(
                    C=1.0,
                    class_weight="balanced",
                    max_iter=1000,
                    random_state=42,
                ),
            ),
        ]
    )


def _stress_candidate_factories() -> list[tuple[str, Callable[[], BaseEstimator]]]:
    """Candidate binary stress models ordered from linear baseline to nonlinear trees."""
    return [
        ("logistic_regression", _make_stress_estimator),
        (
            "random_forest",
            lambda: RandomForestClassifier(
                n_estimators=160,
                max_depth=8,
                min_samples_leaf=3,
                class_weight="balanced_subsample",
                random_state=42,
                n_jobs=1,
            ),
        ),
        (
            "hist_gradient_boosting",
            lambda: HistGradientBoostingClassifier(
                max_iter=150,
                learning_rate=0.06,
                max_leaf_nodes=31,
                min_samples_leaf=10,
                class_weight="balanced",
                random_state=42,
            ),
        ),
    ]


def _evaluate_loso_candidate(
    name: str,
    factory: Callable[[], BaseEstimator],
    x_mat: np.ndarray,
    y_vec: np.ndarray,
    groups: np.ndarray,
    *,
    dataset_status: str,
    n_subjects: int,
) -> tuple[str, ClassificationEvaluationReport]:
    logo = LeaveOneGroupOut()
    oof_pred = np.zeros_like(y_vec)
    for train_idx, val_idx in logo.split(x_mat, y_vec, groups):
        unique_train = np.unique(y_vec[train_idx])
        if len(unique_train) < 2:
            oof_pred[val_idx] = int(unique_train[0])
            continue
        est = factory()
        est.fit(x_mat[train_idx], y_vec[train_idx])
        oof_pred[val_idx] = est.predict(x_mat[val_idx])

    report = evaluate_classification_metrics(
        y_vec,
        oof_pred,
        class_names=["non_stress", "stress"],
        model_name=f"WESAD ECG + Wrist Binary Stress Classifier ({name})",
        dataset_name="WESAD (RespiBAN Chest ECG + Empatica E4 BVP/TEMP/ACC)",
        dataset_status=dataset_status,
        cv_strategy=f"LeaveOneGroupOut ({n_subjects} subjects)",
        num_subjects=n_subjects,
        notes=[],
    )
    return name, report


def select_best_loso_candidate(
    evaluated: list[tuple[str, ClassificationEvaluationReport]],
    *,
    target_accuracy: float = 0.80,
    target_fnr: float = 0.10,
) -> tuple[str, ClassificationEvaluationReport]:
    """Select highest-scoring candidate without rewarding all-positive dummies."""
    accuracy_floor = max(0.55, target_accuracy - 0.15)

    def _score_key(
        item: tuple[str, ClassificationEvaluationReport],
    ) -> tuple[bool, bool, float, float, float]:
        rep = item[1]
        meets_both = (
            rep.accuracy >= target_accuracy and rep.false_negative_rate <= target_fnr
        )
        meets_fnr_safely = (
            rep.false_negative_rate <= target_fnr and rep.accuracy >= accuracy_floor
        )
        return (
            meets_both,
            meets_fnr_safely,
            round(rep.accuracy, 6),
            round(rep.f1_macro, 6),
            -round(rep.false_negative_rate, 6),
        )

    return max(evaluated, key=_score_key)


def train_stress_classifier(
    features_df: pd.DataFrame,
    *,
    output_model_path: Path | None = None,
    report_path: Path | None = None,
    dataset_status: str = "real_dataset",
    target_accuracy: float = 0.80,
    target_fnr: float = 0.10,
    tune_if_below_target: bool = True,
) -> tuple[dict[str, Any], ClassificationEvaluationReport]:
    """Train Leave-One-Subject-Out (LOSO) binary stress classifier on wrist features."""
    req_cols = (*STRESS_FEATURE_COLUMNS, "subject_id", "label")
    missing_cols = [c for c in req_cols if c not in features_df]
    if missing_cols:
        raise ValueError(f"Missing required WESAD columns: {missing_cols}")

    n_subjects = int(features_df["subject_id"].nunique())
    if n_subjects < 2:
        raise ValueError("Need at least 2 subjects for Leave-One-Subject-Out CV")

    x_mat = features_df[list(STRESS_FEATURE_COLUMNS)].to_numpy(dtype=np.float64)
    y_vec = features_df["label"].to_numpy(dtype=np.int64)
    if len(np.unique(y_vec)) < 2:
        raise ValueError("Need samples from both stress and non-stress classes to train classifier")
    groups = features_df["subject_id"].astype(str).to_numpy()

    candidates = _stress_candidate_factories()
    factory_map = dict(candidates)
    base_name, base_factory = candidates[0]
    evaluated: list[tuple[str, ClassificationEvaluationReport]] = [
        _evaluate_loso_candidate(
            base_name,
            base_factory,
            x_mat,
            y_vec,
            groups,
            dataset_status=dataset_status,
            n_subjects=n_subjects,
        )
    ]

    base_report = evaluated[0][1]
    if tune_if_below_target and (
        base_report.accuracy < target_accuracy
        or base_report.false_negative_rate > target_fnr
    ):
        for cand_name, cand_factory in candidates[1:]:
            evaluated.append(
                _evaluate_loso_candidate(
                    cand_name,
                    cand_factory,
                    x_mat,
                    y_vec,
                    groups,
                    dataset_status=dataset_status,
                    n_subjects=n_subjects,
                )
            )

    best_name, best_report = select_best_loso_candidate(
        evaluated,
        target_accuracy=target_accuracy,
        target_fnr=target_fnr,
    )
    comparison_summary = ", ".join(
        f"{n}(acc={r.accuracy * 100.0:.1f}%, fnr={r.false_negative_rate * 100.0:.1f}%)"
        for n, r in evaluated
    )
    report = best_report.model_copy(
        update={
            "model_name": "WESAD ECG + Wrist Binary Stress Classifier",
            "notes": [
                "WESAD Chest ECG (700 Hz) + E4 BVP/TEMP/ACC (64/4/32 Hz) aligned to Chiron "
                "AD8232 ECG (125 Hz) + wrist rates (100/5/100 Hz) via 30s rate-invariant features.",
                "Trained strictly on binary stress (label 2) vs "
                "non-stress (baseline 1 + amusement 3).",
                f"Selected estimator: {best_name} (LOSO comparison: {comparison_summary}).",
            ],
        }
    )

    final_model = factory_map[best_name]()
    final_model.fit(x_mat, y_vec)

    bundle: dict[str, Any] = {
        "model": final_model,
        "estimator_name": best_name,
        "feature_names": list(STRESS_FEATURE_COLUMNS),
        "class_names": ["non_stress", "stress"],
        "dataset_status": dataset_status,
        "loso_candidates": {
            n: {"accuracy": r.accuracy, "fnr": r.false_negative_rate}
            for n, r in evaluated
        },
    }
    if output_model_path is not None:
        output_model_path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(bundle, output_model_path, compress=3)
    if report_path is not None:
        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(render_evaluation_markdown(report), encoding="utf-8")

    return bundle, report
