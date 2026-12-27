import pickle
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import SignalStatus, VitalsReading
from chiron.ml.stress_inference import StressClassifier
from chiron.ml.stress_pipeline import (
    STRESS_FEATURE_COLUMNS,
    extract_stress_window_features,
    load_wesad_dataset,
    load_wesad_subject_features,
    train_stress_classifier,
)


def _synth_ecg_train(
    duration_sec: float,
    fs_hz: float,
    *,
    bpm: float,
    hrv_mod_sec: float,
    amp_mv: float = 1.0,
) -> np.ndarray:
    """Generate a deterministic single-lead ECG R-peak pulse train for tests."""
    n = int(round(duration_sec * fs_hz))
    ecg = np.zeros(n, dtype=np.float64)
    rr_base = 60.0 / max(30.0, bpm)
    t_beat = 0.25
    beat_idx = 0
    while t_beat < duration_sec - 0.1:
        center = int(round(t_beat * fs_hz))
        half_w = max(2, int(round(0.025 * fs_hz)))
        for k in range(max(0, center - half_w), min(n, center + half_w + 1)):
            dt = (k / fs_hz) - t_beat
            ecg[k] += amp_mv * np.exp(-0.5 * (dt / 0.008) ** 2)
        beat_idx += 1
        jitter = hrv_mod_sec * (1.0 if beat_idx % 2 == 0 else -1.0)
        t_beat += max(0.32, rr_base + jitter)
    return ecg


def _write_fake_wesad_subject(subj_dir: Path, subj_id: str) -> Path:
    subj_dir.mkdir(parents=True, exist_ok=True)
    duration_sec = 90
    t_bvp = np.arange(0.0, duration_sec, 1.0 / 64.0)
    t_temp = np.arange(0.0, duration_sec, 1.0 / 4.0)
    t_acc = np.arange(0.0, duration_sec, 1.0 / 32.0)

    # First 45s baseline (label=1, 66 bpm high HRV); second 45s stress (label=2, 108 bpm low HRV).
    bvp_freq = np.where(t_bvp < 45.0, 1.1, 1.8)
    bvp = np.sin(2.0 * np.pi * bvp_freq * t_bvp)[:, None]

    ecg_base = _synth_ecg_train(45.0, 700.0, bpm=66.0, hrv_mod_sec=0.055, amp_mv=1.15)
    ecg_stress = _synth_ecg_train(45.0, 700.0, bpm=108.0, hrv_mod_sec=0.006, amp_mv=0.80)
    ecg = np.concatenate([ecg_base, ecg_stress])[:, None]

    temp = np.where(t_temp < 45.0, 34.0, 33.4)[:, None]
    acc = np.zeros((len(t_acc), 3), dtype=np.float64)
    acc[:, 2] = 64.0  # Empatica E4 encodes 1g as 64 counts

    labels = np.where(np.arange(duration_sec * 700) < 45 * 700, 1, 2)

    payload = {
        "subject": subj_id,
        "signal": {
            "chest": {
                "ECG": ecg,
            },
            "wrist": {
                "BVP": bvp,
                "TEMP": temp,
                "ACC": acc,
            },
        },
        "label": labels,
    }
    pkl_path = subj_dir / f"{subj_id}.pkl"
    with pkl_path.open("wb") as handle:
        pickle.dump(payload, handle)
    return pkl_path


def test_extract_stress_window_features_cross_rate_invariance():
    # WESAD rates (BVP 64 / Chest ECG 700 / TEMP 4 / ACC 32) vs Chiron (100 / 125 / 5 / 100)
    t_e4_bvp = np.arange(0, 30.0, 1.0 / 64.0)
    t_e4_tmp = np.arange(0, 30.0, 1.0 / 4.0)
    t_e4_acc = np.arange(0, 30.0, 1.0 / 32.0)

    t_m_bvp = np.arange(0, 30.0, 1.0 / 100.0)
    t_m_tmp = np.arange(0, 30.0, 1.0 / 5.0)
    t_m_acc = np.arange(0, 30.0, 1.0 / 100.0)

    ecg_wesad = _synth_ecg_train(30.0, 700.0, bpm=75.0, hrv_mod_sec=0.04, amp_mv=1.0)
    ecg_chiron = _synth_ecg_train(30.0, 125.0, bpm=75.0, hrv_mod_sec=0.04, amp_mv=1.0)

    f_e4 = extract_stress_window_features(
        bvp_or_ir=np.sin(2.0 * np.pi * 1.25 * t_e4_bvp),
        bvp_fs_hz=64.0,
        ecg_mv=ecg_wesad,
        ecg_fs_hz=700.0,
        temp_c=np.full_like(t_e4_tmp, 36.4),
        temp_fs_hz=4.0,
        acc_g=np.tile([0.0, 0.0, 1.0], (len(t_e4_acc), 1)),
        acc_fs_hz=32.0,
    )
    f_chiron = extract_stress_window_features(
        bvp_or_ir=np.sin(2.0 * np.pi * 1.25 * t_m_bvp),
        bvp_fs_hz=100.0,
        ecg_mv=ecg_chiron,
        ecg_fs_hz=125.0,
        temp_c=np.full_like(t_m_tmp, 36.4),
        temp_fs_hz=5.0,
        acc_g=np.tile([0.0, 0.0, 1.0], (len(t_m_acc), 1)),
        acc_fs_hz=100.0,
    )
    assert f_e4.shape == (len(STRESS_FEATURE_COLUMNS),)
    assert f_e4[0] == pytest.approx(75.0, abs=2.5)
    assert f_chiron[0] == pytest.approx(75.0, abs=2.5)
    assert f_e4[4] == pytest.approx(f_chiron[4], abs=2.5)  # ECG HR bpm matches
    assert f_e4[7] == pytest.approx(f_chiron[7], abs=1e-4)  # Temp mean matches
    assert f_e4[10] == pytest.approx(1.0, abs=1e-3)        # Acc 1g matches


def test_wesad_subject_loader_and_loso_training(tmp_path: Path, thresholds_path: Path):
    for sid in ("S2", "S3", "S4", "S5"):
        _write_fake_wesad_subject(tmp_path / sid, sid)

    s2_df = load_wesad_subject_features(
        tmp_path / "S2" / "S2.pkl", window_sec=30.0, stride_sec=15.0
    )
    assert not s2_df.empty
    assert set(s2_df["label"]).issubset({0, 1})

    full_df = load_wesad_dataset(tmp_path, window_sec=30.0, stride_sec=15.0)
    assert isinstance(full_df, pd.DataFrame)
    assert full_df["subject_id"].nunique() == 4

    model_path = tmp_path / "stress_model.joblib"
    report_path = tmp_path / "stress_report.md"
    bundle, report = train_stress_classifier(
        full_df,
        output_model_path=model_path,
        report_path=report_path,
        dataset_status="synthetic_smoke_only",
    )
    assert model_path.exists()
    assert report_path.exists()
    assert bundle["feature_names"] == list(STRESS_FEATURE_COLUMNS)
    assert report.accuracy >= 0.85

    clf = StressClassifier(model_path=model_path)
    t_bvp = np.arange(0, 30.0, 1.0 / 100.0)
    t_tmp = np.arange(0, 30.0, 1.0 / 5.0)
    t_acc = np.arange(0, 30.0, 1.0 / 100.0)
    ecg_stress_win = _synth_ecg_train(30.0, 125.0, bpm=108.0, hrv_mod_sec=0.006, amp_mv=0.80)

    pred_stress = clf.predict_from_windows(
        bvp_or_ir=np.sin(2.0 * np.pi * 1.8 * t_bvp),
        bvp_fs_hz=100.0,
        ecg_mv=ecg_stress_win,
        ecg_fs_hz=125.0,
        temp_c=np.full_like(t_tmp, 33.4),
        temp_fs_hz=5.0,
        acc_g=np.tile([0.0, 0.0, 1.0], (len(t_acc), 1)),
        acc_fs_hz=100.0,
        thresholds=load_thresholds_config(thresholds_path).stress,
    )
    assert pred_stress.used_fallback_heuristic is False
    assert pred_stress.stress_prob > 0.5

    # Also verify heuristic fallback on VitalsReading when no model exists
    heuristic_clf = StressClassifier(model_path=Path("Z:/nonexistent/stress.joblib"))
    pred_h = heuristic_clf.predict_from_vitals(
        VitalsReading(hr_bpm=112.0, spo2_pct=98.0, skin_temp_c=36.5, ecg_mv=0.85, ecg_hrv_ms=18.0),
        thresholds=load_thresholds_config(thresholds_path).stress,
    )
    assert pred_h.used_fallback_heuristic is True
    assert pred_h.status == SignalStatus.FAIL


def test_train_stress_classifier_tunes_candidate_when_linear_baseline_underperforms(
    tmp_path: Path,
):
    rng = np.random.default_rng(7)
    rows: list[dict[str, float | int | str]] = []
    # Nonlinear radial/XOR pattern across 4 subjects where linear boundary gets ~50% accuracy
    quadrants = [
        (-1.0, -1.0, 0),
        (1.0, 1.0, 0),
        (-1.0, 1.0, 1),
        (1.0, -1.0, 1),
    ]
    for s_idx in range(4):
        sid = f"S{s_idx + 10}"
        win = 0
        for q_hr, q_hrv, label in quadrants:
            for _ in range(10):
                rows.append(
                    {
                        "subject_id": sid,
                        "label": label,
                        "window_index": win,
                        "hr_bpm_est": float(82.0 + 16.0 * q_hr + rng.normal(0.0, 1.2)),
                        "hrv_sdnn_ms": float(45.0 + rng.normal(0.0, 2.0)),
                        "bvp_ac_rms_norm": float(0.62 + rng.normal(0.0, 0.03)),
                        "ecg_rms_mv": float(0.25 + abs(rng.normal(0.0, 0.02))),
                        "ecg_hr_bpm": float(82.0 + 14.0 * q_hrv + rng.normal(0.0, 1.2)),
                        "ecg_hrv_rmssd_ms": float(42.0 + 18.0 * q_hrv + rng.normal(0.0, 1.5)),
                        "ecg_pnn50_pct": float(18.0 + 8.0 * q_hrv + abs(rng.normal(0.0, 1.0))),
                        "temp_mean_c": float(33.5 + rng.normal(0.0, 0.1)),
                        "temp_std_c": 0.03,
                        "temp_slope_c_per_s": 0.0,
                        "acc_mag_mean_g": 1.0,
                        "acc_mag_std_g": 0.02,
                    }
                )
                win += 1

    df = pd.DataFrame(
        rows,
        columns=["subject_id", "label", "window_index", *STRESS_FEATURE_COLUMNS],
    )
    bundle, report = train_stress_classifier(
        df,
        output_model_path=tmp_path / "tuned_stress.joblib",
        report_path=tmp_path / "tuned_report.md",
        dataset_status="synthetic_smoke_only",
        target_accuracy=0.80,
        target_fnr=0.10,
        tune_if_below_target=True,
    )
    assert report.accuracy >= 0.85
    assert report.false_negative_rate <= 0.15
    assert bundle["estimator_name"] != "logistic_regression"


def test_train_stress_classifier_rejects_single_class_and_avoids_degenerate_fnr_pick():
    from chiron.ml.evaluation import evaluate_classification_metrics
    from chiron.ml.stress_pipeline import select_best_loso_candidate

    single_class_df = pd.DataFrame(
        [
            {
                "subject_id": sid,
                "label": 0,
                "window_index": idx,
                **{col: 1.0 for col in STRESS_FEATURE_COLUMNS},
            }
            for sid in ("S2", "S3")
            for idx in range(4)
        ]
    )
    with pytest.raises(ValueError, match="both"):
        train_stress_classifier(single_class_df, dataset_status="synthetic_smoke_only")

    # Degenerate all-positive classifier (acc=0.30, fnr=0.00) must NOT beat accurate model
    y_true = [0] * 70 + [1] * 30
    deg_pred = [1] * 100
    good_pred = [0] * 67 + [1] * 3 + [0] * 4 + [1] * 26  # 93% acc, 13.3% fnr
    deg_rep = evaluate_classification_metrics(
        y_true,
        deg_pred,
        class_names=["non_stress", "stress"],
        model_name="deg",
        dataset_name="WESAD",
        dataset_status="synthetic_smoke_only",
        cv_strategy="LOSO",
        num_subjects=2,
    )
    good_rep = evaluate_classification_metrics(
        y_true,
        good_pred,
        class_names=["non_stress", "stress"],
        model_name="good",
        dataset_name="WESAD",
        dataset_status="synthetic_smoke_only",
        cv_strategy="LOSO",
        num_subjects=2,
    )
    best_name, _ = select_best_loso_candidate(
        [("degenerate_all_pos", deg_rep), ("good_model", good_rep)],
        target_accuracy=0.80,
        target_fnr=0.10,
    )
    assert best_name == "good_model"
