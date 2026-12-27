from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import EyeAlertnessFeatures, SignalStatus
from chiron.ml.fatigue_inference import FatigueClassifier
from chiron.ml.fatigue_pipeline import (
    FATIGUE_FEATURE_COLUMNS,
    eye_features_to_vector,
    iter_uta_rldd_videos,
    parse_uta_rldd_video_label,
    train_fatigue_classifier,
)


def _synthetic_fatigue_df(*, separable: bool) -> pd.DataFrame:
    rng = np.random.default_rng(123)
    rows = []
    for subj in range(1, 7):
        sid = f"S{subj:02d}"
        for _win in range(6):
            if separable:
                rows.append(
                    {
                        "subject_id": sid,
                        "label": 0,
                        "ear": 0.31 + rng.normal(0, 0.015),
                        "blink_rate_bpm": 15.0 + rng.normal(0, 2.0),
                        "perclos_pct": 4.0 + abs(rng.normal(0, 2.0)),
                        "mar": 0.18 + abs(rng.normal(0, 0.03)),
                        "yawn_count": 0,
                        "head_pitch_deg": 2.0 + rng.normal(0, 2.0),
                        "chin_nose_ratio": 0.90 + rng.normal(0, 0.03),
                    }
                )
                rows.append(
                    {
                        "subject_id": sid,
                        "label": 1,
                        "ear": 0.24 + rng.normal(0, 0.015),
                        "blink_rate_bpm": 22.0 + rng.normal(0, 2.0),
                        "perclos_pct": 18.0 + rng.normal(0, 2.0),
                        "mar": 0.42 + rng.normal(0, 0.04),
                        "yawn_count": 2,
                        "head_pitch_deg": 11.0 + rng.normal(0, 2.0),
                        "chin_nose_ratio": 0.80 + rng.normal(0, 0.02),
                    }
                )
                rows.append(
                    {
                        "subject_id": sid,
                        "label": 2,
                        "ear": 0.16 + rng.normal(0, 0.015),
                        "blink_rate_bpm": 8.0 + rng.normal(0, 1.5),
                        "perclos_pct": 42.0 + rng.normal(0, 3.0),
                        "mar": 0.72 + rng.normal(0, 0.04),
                        "yawn_count": 4,
                        "head_pitch_deg": 22.0 + rng.normal(0, 2.0),
                        "chin_nose_ratio": 0.68 + rng.normal(0, 0.02),
                    }
                )
            else:
                # Blurry boundary between low_vigilance (1) and drowsy (2), clear vs alert (0)
                rows.append(
                    {
                        "subject_id": sid,
                        "label": 0,
                        "ear": 0.32,
                        "blink_rate_bpm": 14.0,
                        "perclos_pct": 3.0,
                        "mar": 0.16,
                        "yawn_count": 0,
                        "head_pitch_deg": 1.0,
                        "chin_nose_ratio": 0.92,
                    }
                )
                for lbl in (1, 2):
                    rows.append(
                        {
                            "subject_id": sid,
                            "label": lbl,
                            "ear": 0.18 + rng.normal(0, 0.01),
                            "blink_rate_bpm": 10.0 + rng.normal(0, 1.0),
                            "perclos_pct": 35.0 + rng.normal(0, 1.0),
                            "mar": 0.68 + rng.normal(0, 0.01),
                            "yawn_count": 3,
                            "head_pitch_deg": 18.0 + rng.normal(0, 1.0),
                            "chin_nose_ratio": 0.71 + rng.normal(0, 0.01),
                        }
                    )
    return pd.DataFrame(rows)


def test_parse_uta_rldd_video_labels_and_directory_scan(tmp_path: Path):
    assert parse_uta_rldd_video_label(Path("0.mp4")) == 0
    assert parse_uta_rldd_video_label(Path("5.mov")) == 1
    assert parse_uta_rldd_video_label(Path("10.avi")) == 2
    with pytest.raises(ValueError):
        parse_uta_rldd_video_label(Path("unknown.mp4"))

    fold = tmp_path / "Fold1" / "01"
    fold.mkdir(parents=True)
    for stem in ("0.mp4", "5.mp4", "10.mp4"):
        (fold / stem).write_bytes(b"fake")
    found = iter_uta_rldd_videos(tmp_path)
    assert len(found) == 3
    assert {item[0] for item in found} == {"01"}
    assert [item[1] for item in found] == [0, 1, 2]


def test_eye_features_to_vector_order():
    feat = EyeAlertnessFeatures(
        ear=0.29,
        blink_rate_bpm=15.0,
        perclos_pct=5.0,
        mar=0.18,
        yawn_count=0,
        head_pitch_deg=3.0,
        chin_nose_ratio=0.90,
    )
    vec = eye_features_to_vector(feat)
    assert vec.shape == (len(FATIGUE_FEATURE_COLUMNS),)
    assert vec[0] == pytest.approx(0.29)
    assert vec[6] == pytest.approx(0.90)


def test_train_fatigue_three_class_and_automatic_binary_fallback(tmp_path: Path):
    sep_df = _synthetic_fatigue_df(separable=True)
    model_path = tmp_path / "fatigue_3c.joblib"
    report_path = tmp_path / "fatigue_3c.md"
    bundle, report = train_fatigue_classifier(
        sep_df,
        output_model_path=model_path,
        report_path=report_path,
        dataset_status="synthetic_smoke_only",
    )
    assert bundle["mode"] == "three_class"
    assert report.accuracy >= 0.80
    assert model_path.exists()
    assert report_path.exists()

    clf = FatigueClassifier(model_path=model_path)
    pred = clf.predict(
        EyeAlertnessFeatures(
            ear=0.16,
            blink_rate_bpm=8.0,
            perclos_pct=42.0,
            mar=0.72,
            yawn_count=4,
            head_pitch_deg=22.0,
            chin_nose_ratio=0.68,
        )
    )
    assert pred.status == SignalStatus.FAIL
    assert pred.used_fallback_heuristic is False

    # When 3-class accuracy < 0.80, pipeline automatically switches to binary alert vs not_alert
    ambig_df = _synthetic_fatigue_df(separable=False)
    bin_model = tmp_path / "fatigue_bin.joblib"
    bin_bundle, bin_report = train_fatigue_classifier(
        ambig_df,
        output_model_path=bin_model,
        dataset_status="synthetic_smoke_only",
    )
    assert bin_bundle["mode"] == "binary_fallback"
    assert len(bin_report.class_names) == 2
    assert bin_report.accuracy >= 0.85


def test_fatigue_heuristic_fallback_when_no_model_artifact(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path).eye_alertness
    clf = FatigueClassifier(model_path=Path("Z:/nonexistent/fatigue.joblib"), strict=False)
    pred_ok = clf.predict(
        EyeAlertnessFeatures(
            ear=0.31,
            blink_rate_bpm=14.0,
            perclos_pct=4.0,
            mar=0.18,
            yawn_count=0,
            head_pitch_deg=2.0,
            chin_nose_ratio=0.90,
        ),
        thresholds=cfg,
    )
    assert pred_ok.used_fallback_heuristic is True
    assert pred_ok.status == SignalStatus.OK


def test_physiological_guardrails_prevent_false_positive_warn_or_fail(thresholds_path: Path):
    """Alert subjects with low PERCLOS, 0 yawns, and upright head must NEVER be flagged WARN/FAIL."""
    cfg = load_thresholds_config(thresholds_path).eye_alertness
    # Test with trained model if present, or heuristic fallback
    repo_model = Path(__file__).resolve().parents[2] / "models" / "fatigue_model.joblib"
    clf = FatigueClassifier(model_path=repo_model if repo_model.exists() else None, strict=False)

    # 1. Clinician with natural smaller palpebral aperture (EAR ~ 0.22) but fully alert:
    # 0 yawns, PERCLOS = 3.5%, head pitch = 1.0 deg
    alert_feat = EyeAlertnessFeatures(
        ear=0.22,
        blink_rate_bpm=16.0,
        perclos_pct=3.5,
        mar=0.17,
        yawn_count=0,
        head_pitch_deg=1.0,
        chin_nose_ratio=0.89,
    )
    pred = clf.predict(alert_feat, thresholds=cfg)
    assert pred.status == SignalStatus.OK
    assert pred.label == "alert"
    assert pred.fatigue_prob <= 0.30
    assert "nominal" in pred.reasons[0].lower()

    # 1b. Alert clinician with PERCLOS = 13.5% (< 15% caution threshold) must NOT be flagged WARN
    alert_feat_135 = EyeAlertnessFeatures(
        ear=0.20,
        blink_rate_bpm=15.0,
        perclos_pct=13.5,
        mar=0.18,
        yawn_count=0,
        head_pitch_deg=2.0,
        chin_nose_ratio=0.92,
    )
    pred_135 = clf.predict(alert_feat_135, thresholds=cfg)
    assert pred_135.status == SignalStatus.OK
    assert pred_135.label == "alert"
    assert pred_135.fatigue_prob <= 0.25
    assert "nominal" in pred_135.reasons[0].lower()

    # 2. Severe fatigue: PERCLOS >= 30% or yawns >= 4 -> MUST flag FAIL
    severe_feat = EyeAlertnessFeatures(
        ear=0.15,
        blink_rate_bpm=7.0,
        perclos_pct=36.0,
        mar=0.75,
        yawn_count=4,
        head_pitch_deg=22.0,
        chin_nose_ratio=0.67,
    )
    pred_severe = clf.predict(severe_feat, thresholds=cfg)
    assert pred_severe.status == SignalStatus.FAIL
    assert pred_severe.label == "drowsy"

    # 3. Moderate fatigue: PERCLOS in caution range (15-30%) or 2-3 yawns -> flags WARN
    caution_feat = EyeAlertnessFeatures(
        ear=0.20,
        blink_rate_bpm=22.0,
        perclos_pct=18.0,
        mar=0.45,
        yawn_count=2,
        head_pitch_deg=12.0,
        chin_nose_ratio=0.79,
    )
    pred_caution = clf.predict(caution_feat, thresholds=cfg)
    assert pred_caution.status == SignalStatus.WARN

    # 4. Postural sag / head droop (pitch >= 18 deg or pitch >= 12 deg + chin sag) flags WARN
    sag_feat = EyeAlertnessFeatures(
        ear=0.25,
        blink_rate_bpm=15.0,
        perclos_pct=4.0,
        mar=0.18,
        yawn_count=0,
        head_pitch_deg=19.0,
        chin_nose_ratio=0.70,
    )
    pred_sag = clf.predict(sag_feat, thresholds=cfg)
    assert pred_sag.status == SignalStatus.WARN
    assert any("Head droop detected" in r for r in pred_sag.reasons)

    # 5. Upright clinician looking at display (pitch = 5.0 deg, natural face chin_nose_ratio = 0.74)
    #    MUST NOT be falsely flagged as head droop or WARN
    upright_feat = EyeAlertnessFeatures(
        ear=0.24,
        blink_rate_bpm=16.0,
        perclos_pct=6.0,
        mar=0.18,
        yawn_count=0,
        head_pitch_deg=5.0,
        chin_nose_ratio=0.74,
    )
    pred_upright = clf.predict(upright_feat, thresholds=cfg)
    assert pred_upright.status == SignalStatus.OK
    assert pred_upright.label == "alert"
    assert pred_upright.fatigue_prob <= 0.25
    assert not any("Head droop" in r for r in pred_upright.reasons)


