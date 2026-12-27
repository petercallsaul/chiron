"""TDD unit tests for Chiron deterministic multi-signal fusion engine."""

from __future__ import annotations

from pathlib import Path

from chiron.core.config_loader import load_thresholds_config
from chiron.core.schemas import (
    EyeAlertnessFeatures,
    ReadinessState,
    SignalStatus,
    TremorResult,
    VitalsReading,
)
from chiron.fusion.fusion_engine import (
    evaluate_fatigue_verdict,
    evaluate_stress_verdict,
    evaluate_tremor_verdict,
    evaluate_vitals_verdict,
    fuse_screening_signals,
)
from chiron.ml.fatigue_inference import FatiguePrediction
from chiron.ml.stress_inference import StressPrediction


def _healthy_vitals() -> VitalsReading:
    return VitalsReading(hr_bpm=72.0, spo2_pct=98.2, skin_temp_c=36.4, ecg_mv=0.85, ecg_hrv_ms=54.0)


def _healthy_fatigue_pred() -> FatiguePrediction:
    return FatiguePrediction(
        status=SignalStatus.OK,
        label="alert",
        fatigue_prob=0.10,
        probabilities={"alert": 0.90, "not_alert": 0.10},
        model_mode="binary_fallback",
        used_fallback_heuristic=False,
        reasons=["Eye closure, yawns, and head posture nominal"],
    )


def _healthy_stress_pred() -> StressPrediction:
    return StressPrediction(
        status=SignalStatus.OK,
        label="non_stress",
        stress_prob=0.12,
        used_fallback_heuristic=False,
        reasons=["Wrist BVP/EDA stress probability low (12.0%)"],
    )


def _steady_tremor() -> TremorResult:
    return TremorResult(
        gyro_band_power=0.015,
        camera_band_energy=0.012,
        dominant_freq_hz=6.1,
        disagreement_delta=0.003,
        status=SignalStatus.OK,
        retest_required=False,
    )


def test_fusion_all_nominal_produces_fit(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    result = fuse_screening_signals(
        session_id="sess-fit-01",
        surgeon_id="surg-01",
        thresholds=cfg,
        fatigue_verdict=evaluate_fatigue_verdict(_healthy_fatigue_pred()),
        stress_verdict=evaluate_stress_verdict(_healthy_stress_pred()),
        vitals_verdict=evaluate_vitals_verdict(_healthy_vitals(), cfg),
        tremor_verdict=evaluate_tremor_verdict(_steady_tremor(), cfg),
    )
    assert result.readiness == ReadinessState.FIT
    assert result.composite_score < cfg.fusion.caution_score_threshold
    assert result.retest_recommended_sec is None
    assert len(result.verdicts) == 4
    assert result.reasons


def test_fusion_moderate_fatigue_triggers_caution_with_retest_timer(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    warn_fatigue = FatiguePrediction(
        status=SignalStatus.WARN,
        label="low_vigilance",
        fatigue_prob=0.60,
        probabilities={},
        model_mode="three_class",
        used_fallback_heuristic=False,
        reasons=["PERCLOS elevated (19.0% >= 15%)"],
    )
    result = fuse_screening_signals(
        session_id="sess-caution-01",
        surgeon_id="surg-01",
        thresholds=cfg,
        fatigue_verdict=evaluate_fatigue_verdict(warn_fatigue),
        stress_verdict=evaluate_stress_verdict(_healthy_stress_pred()),
        vitals_verdict=evaluate_vitals_verdict(_healthy_vitals(), cfg),
        tremor_verdict=evaluate_tremor_verdict(_steady_tremor(), cfg),
    )
    assert result.readiness == ReadinessState.CAUTION
    assert result.retest_recommended_sec == cfg.assessment.retest_cooldown_sec
    assert any("PERCLOS elevated" in r for r in result.reasons)


def test_fusion_critical_vitals_triggers_hard_unfit(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    bad_vitals = VitalsReading(
        hr_bpm=128.0, spo2_pct=89.5, skin_temp_c=38.2, ecg_mv=0.72, ecg_hrv_ms=20.0
    )
    vitals_v = evaluate_vitals_verdict(bad_vitals, cfg)
    assert vitals_v.status == SignalStatus.FAIL

    result = fuse_screening_signals(
        session_id="sess-vitals-01",
        surgeon_id="surg-02",
        thresholds=cfg,
        fatigue_verdict=evaluate_fatigue_verdict(_healthy_fatigue_pred()),
        stress_verdict=evaluate_stress_verdict(_healthy_stress_pred()),
        vitals_verdict=vitals_v,
        tremor_verdict=evaluate_tremor_verdict(_steady_tremor(), cfg),
    )
    assert result.readiness == ReadinessState.UNFIT
    assert any("SpO2" in r for r in result.reasons)


def test_fusion_severe_tremor_triggers_unfit(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    bad_tremor = TremorResult(
        gyro_band_power=0.32,
        camera_band_energy=0.29,
        dominant_freq_hz=6.5,
        disagreement_delta=0.03,
        status=SignalStatus.FAIL,
        retest_required=False,
    )
    tremor_v = evaluate_tremor_verdict(bad_tremor, cfg)
    assert tremor_v.status == SignalStatus.FAIL

    result = fuse_screening_signals(
        session_id="sess-tremor-01",
        surgeon_id="surg-03",
        thresholds=cfg,
        fatigue_verdict=evaluate_fatigue_verdict(_healthy_fatigue_pred()),
        stress_verdict=evaluate_stress_verdict(_healthy_stress_pred()),
        vitals_verdict=evaluate_vitals_verdict(_healthy_vitals(), cfg),
        tremor_verdict=tremor_v,
    )
    assert result.readiness == ReadinessState.UNFIT
    assert any("tremor" in r.lower() for r in result.reasons)


def test_fusion_never_silently_ignores_missing_or_uncertain_signal(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    uncertain_tremor = TremorResult(
        gyro_band_power=0.25,
        camera_band_energy=0.02,
        dominant_freq_hz=6.2,
        disagreement_delta=0.23,
        status=SignalStatus.UNCERTAIN,
        retest_required=True,
    )
    result_unc = fuse_screening_signals(
        session_id="sess-unc-01",
        surgeon_id="surg-04",
        thresholds=cfg,
        fatigue_verdict=evaluate_fatigue_verdict(_healthy_fatigue_pred()),
        stress_verdict=evaluate_stress_verdict(_healthy_stress_pred()),
        vitals_verdict=evaluate_vitals_verdict(_healthy_vitals(), cfg),
        tremor_verdict=evaluate_tremor_verdict(uncertain_tremor, cfg),
    )
    assert result_unc.readiness != ReadinessState.FIT
    assert result_unc.retest_recommended_sec == cfg.assessment.retest_cooldown_sec
    assert any("uncertain" in r.lower() for r in result_unc.reasons)

    # Missing signal test
    result_miss = fuse_screening_signals(
        session_id="sess-miss-01",
        surgeon_id="surg-04",
        thresholds=cfg,
        fatigue_verdict=evaluate_fatigue_verdict(
            None,
            raw_features=EyeAlertnessFeatures(
                ear=0.31,
                blink_rate_bpm=14.0,
                perclos_pct=4.0,
                mar=0.18,
                yawn_count=0,
                head_pitch_deg=2.0,
                chin_nose_ratio=0.98,
            ),
        ),
        stress_verdict=None,
        vitals_verdict=evaluate_vitals_verdict(_healthy_vitals(), cfg),
        tremor_verdict=evaluate_tremor_verdict(_steady_tremor(), cfg),
    )
    assert result_miss.readiness != ReadinessState.FIT
    assert any("missing" in r.lower() for r in result_miss.reasons)


def test_vitals_rppg_disagreement_marks_uncertain(thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    cfg.rppg.enabled = True
    verdict = evaluate_vitals_verdict(_healthy_vitals(), cfg, rppg_hr_bpm=102.0)
    assert verdict.status == SignalStatus.UNCERTAIN
    assert any("rppg" in r.lower() for r in verdict.reasons)
