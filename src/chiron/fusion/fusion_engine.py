"""Deterministic rule-based multi-signal fusion engine for Chiron screening."""

from __future__ import annotations

from chiron.core.config_loader import ChironThresholdsConfig
from chiron.core.schemas import (
    AssessmentResult,
    EyeAlertnessFeatures,
    ReadinessState,
    SignalStatus,
    SignalVerdict,
    TremorResult,
    VitalsReading,
    utc_now,
)
from chiron.ml.fatigue_inference import FatiguePrediction
from chiron.ml.stress_inference import StressPrediction

_CANONICAL_SIGNAL_NAMES = ("fatigue", "stress", "vitals", "tremor")


def _missing_verdict(signal_name: str, detail: str) -> SignalVerdict:
    return SignalVerdict(
        signal_name=signal_name,
        status=SignalStatus.MISSING,
        score=0.45,
        reasons=[f"Signal '{signal_name}' MISSING ({detail})"],
        metrics={},
    )


def evaluate_fatigue_verdict(
    prediction: FatiguePrediction | None,
    *,
    raw_features: EyeAlertnessFeatures | None = None,
) -> SignalVerdict:
    """Convert a FatigueClassifier prediction into a normalized SignalVerdict."""
    if prediction is None:
        return _missing_verdict("fatigue", "eye/head alertness metrics unavailable")

    prob = float(prediction.fatigue_prob)
    if prediction.status == SignalStatus.FAIL:
        score = max(0.85, prob)
    elif prediction.status == SignalStatus.WARN:
        score = max(0.50, min(0.74, prob))
    elif prediction.status in (SignalStatus.UNCERTAIN, SignalStatus.MISSING):
        score = 0.45
    else:
        score = min(0.30, prob)

    metrics: dict[str, float] = {"fatigue_prob": round(prob, 4)}
    if raw_features is not None:
        metrics.update(
            {
                "ear": round(float(raw_features.ear), 4),
                "perclos_pct": round(float(raw_features.perclos_pct), 2),
                "yawn_count": float(raw_features.yawn_count),
                "head_pitch_deg": round(float(raw_features.head_pitch_deg), 2),
            }
        )

    reasons = list(prediction.reasons) or [f"Fatigue status: {prediction.label}"]
    return SignalVerdict(
        signal_name="fatigue",
        status=prediction.status,
        score=round(float(score), 4),
        reasons=reasons,
        metrics=metrics,
    )


def evaluate_stress_verdict(
    prediction: StressPrediction | None,
    *,
    vitals: VitalsReading | None = None,
) -> SignalVerdict:
    """Convert a StressClassifier prediction into a normalized SignalVerdict."""
    if prediction is None:
        return _missing_verdict("stress", "needs a measured pulse wave, ECG and skin temperature")

    prob = float(prediction.stress_prob)
    if prediction.status == SignalStatus.FAIL:
        score = max(0.85, prob)
    elif prediction.status == SignalStatus.WARN:
        score = max(0.50, min(0.74, prob))
    elif prediction.status in (SignalStatus.UNCERTAIN, SignalStatus.MISSING):
        score = 0.45
    else:
        score = min(0.30, prob)

    metrics: dict[str, float] = {"stress_prob": round(prob, 4)}
    if vitals is not None:
        if vitals.ecg_mv is not None:
            metrics["ecg_mv"] = round(float(vitals.ecg_mv), 3)
        if vitals.ecg_hrv_ms is not None:
            metrics["ecg_hrv_ms"] = round(float(vitals.ecg_hrv_ms), 2)

    reasons = list(prediction.reasons) or [f"Autonomic stress: {prediction.label}"]
    return SignalVerdict(
        signal_name="stress",
        status=prediction.status,
        score=round(float(score), 4),
        reasons=reasons,
        metrics=metrics,
    )


def evaluate_vitals_verdict(
    vitals: VitalsReading | None,
    thresholds: ChironThresholdsConfig,
    *,
    rppg_hr_bpm: float | None = None,
) -> SignalVerdict:
    """Evaluate HR, SpO2, skin temperature, and optional rPPG cross-check vs YAML config."""
    if vitals is None or (
        vitals.hr_bpm is None and vitals.spo2_pct is None and vitals.skin_temp_c is None
    ):
        return _missing_verdict("vitals", "no pulse, SpO2 or skin temperature measured")

    vcfg = thresholds.vitals
    fail_reasons: list[str] = []
    warn_reasons: list[str] = []
    uncertain_reasons: list[str] = []

    # An unmeasured vital is never judged against a limit; it only makes the verdict uncertain.
    if vitals.spo2_pct is None:
        uncertain_reasons.append("SpO2 not measured: no clear pulse at the finger sensor")
    elif vitals.spo2_pct < vcfg.spo2_unfit_pct:
        fail_reasons.append(
            f"Critical hypoxemia: SpO2 {vitals.spo2_pct:.1f}% < {vcfg.spo2_unfit_pct:.1f}%"
        )
    elif vitals.spo2_pct < vcfg.spo2_min_pct:
        warn_reasons.append(
            f"Borderline SpO2 {vitals.spo2_pct:.1f}% < {vcfg.spo2_min_pct:.1f}%"
        )

    if vitals.hr_bpm is None:
        uncertain_reasons.append("Heart rate not measured: no clear pulse or ECG heartbeat")
    elif vitals.hr_bpm < vcfg.hr_min_bpm:
        fail_reasons.append(
            f"Bradycardia threshold breached: HR {vitals.hr_bpm:.1f} < {vcfg.hr_min_bpm:.1f} bpm"
        )
    elif vitals.hr_bpm >= vcfg.hr_max_bpm:
        fail_reasons.append(
            f"Critical tachycardia: HR {vitals.hr_bpm:.1f} >= {vcfg.hr_max_bpm:.1f} bpm"
        )
    elif vitals.hr_bpm >= vcfg.hr_caution_high_bpm:
        warn_reasons.append(
            f"Elevated heart rate {vitals.hr_bpm:.1f} >= {vcfg.hr_caution_high_bpm:.1f} bpm"
        )

    if vitals.skin_temp_c is None:
        uncertain_reasons.append("Skin temperature not measured: sensor is not facing skin")
    elif vitals.skin_temp_c < vcfg.skin_temp_min_c:
        fail_reasons.append(
            f"Low skin temperature {vitals.skin_temp_c:.2f} < {vcfg.skin_temp_min_c:.2f} C"
        )
    elif vitals.skin_temp_c >= vcfg.skin_temp_max_c:
        fail_reasons.append(
            f"High skin temperature {vitals.skin_temp_c:.2f} >= {vcfg.skin_temp_max_c:.2f} C"
        )
    elif vitals.skin_temp_c >= vcfg.skin_temp_caution_high_c:
        warn_reasons.append(
            f"Mildly elevated skin temp {vitals.skin_temp_c:.2f} >= "
            f"{vcfg.skin_temp_caution_high_c:.2f} C"
        )

    if thresholds.rppg.enabled and rppg_hr_bpm is not None and vitals.hr_bpm is not None:
        delta = abs(float(vitals.hr_bpm) - float(rppg_hr_bpm))
        if delta > thresholds.rppg.cross_check_margin_bpm:
            uncertain_reasons.append(
                f"Vitals uncertain: rPPG HR ({rppg_hr_bpm:.1f} bpm) disagrees with wristband HR "
                f"({vitals.hr_bpm:.1f} bpm, delta={delta:.1f} > "
                f"{thresholds.rppg.cross_check_margin_bpm:.1f} bpm)"
            )

    metrics = {
        name: round(float(value), 3 if name == "ecg_mv" else 2)
        for name, value in vitals.model_dump(exclude={"timestamp_utc"}).items()
        if value is not None
    }
    if rppg_hr_bpm is not None:
        metrics["rppg_hr_bpm"] = round(float(rppg_hr_bpm), 2)

    if fail_reasons:
        return SignalVerdict(
            signal_name="vitals",
            status=SignalStatus.FAIL,
            score=0.95,
            reasons=fail_reasons + warn_reasons + uncertain_reasons,
            metrics=metrics,
        )
    if uncertain_reasons:
        return SignalVerdict(
            signal_name="vitals",
            status=SignalStatus.UNCERTAIN,
            score=0.45,
            reasons=uncertain_reasons + warn_reasons,
            metrics=metrics,
        )
    if warn_reasons:
        return SignalVerdict(
            signal_name="vitals",
            status=SignalStatus.WARN,
            score=0.58,
            reasons=warn_reasons,
            metrics=metrics,
        )
    return SignalVerdict(
        signal_name="vitals",
        status=SignalStatus.OK,
        score=0.05,
        reasons=["Heart rate, SpO2, and skin temperature within nominal limits"],
        metrics=metrics,
    )


def evaluate_tremor_verdict(
    tremor: TremorResult | None,
    thresholds: ChironThresholdsConfig,
) -> SignalVerdict:
    """Evaluate 4-12 Hz wrist/hand tremor and camera-vs-gyro agreement vs YAML config."""
    if tremor is None:
        return _missing_verdict("tremor", "20 s hand-steadiness window unavailable")

    tcfg = thresholds.tremor
    metrics = {
        "gyro_band_power": round(float(tremor.gyro_band_power), 5),
        "camera_band_energy": round(float(tremor.camera_band_energy), 5),
        "dominant_freq_hz": round(float(tremor.dominant_freq_hz), 2),
        "disagreement_delta": round(float(tremor.disagreement_delta), 5),
    }

    if tremor.status == SignalStatus.UNCERTAIN or tremor.retest_required:
        return SignalVerdict(
            signal_name="tremor",
            status=SignalStatus.UNCERTAIN,
            score=0.45,
            reasons=[
                f"Signal 'tremor' marked UNCERTAIN: gyro ({tremor.gyro_band_power:.3f}) vs camera "
                f"({tremor.camera_band_energy:.3f}) delta={tremor.disagreement_delta:.3f} > "
                f"{tcfg.cross_check_margin:.3f}; re-test requested"
            ],
            metrics=metrics,
        )

    if (
        tremor.status == SignalStatus.FAIL
        or tremor.gyro_band_power >= tcfg.gyro_power_unfit
        or tremor.camera_band_energy >= tcfg.camera_energy_unfit
    ):
        return SignalVerdict(
            signal_name="tremor",
            status=SignalStatus.FAIL,
            score=0.92,
            reasons=[
                f"Excessive 4-12 Hz hand tremor at {tremor.dominant_freq_hz:.1f} Hz "
                f"(gyro={tremor.gyro_band_power:.3f}, cam={tremor.camera_band_energy:.3f})"
            ],
            metrics=metrics,
        )

    if (
        tremor.status == SignalStatus.WARN
        or tremor.gyro_band_power >= tcfg.gyro_power_caution
        or tremor.camera_band_energy >= tcfg.camera_energy_caution
    ):
        return SignalVerdict(
            signal_name="tremor",
            status=SignalStatus.WARN,
            score=0.58,
            reasons=[
                f"Elevated 4-12 Hz micro-tremor at {tremor.dominant_freq_hz:.1f} Hz "
                f"(gyro={tremor.gyro_band_power:.3f}, cam={tremor.camera_band_energy:.3f})"
            ],
            metrics=metrics,
        )

    return SignalVerdict(
        signal_name="tremor",
        status=SignalStatus.OK,
        score=0.05,
        reasons=[
            f"Hands steady in 4-12 Hz band (gyro={tremor.gyro_band_power:.3f}, "
            f"cam={tremor.camera_band_energy:.3f})"
        ],
        metrics=metrics,
    )


def fuse_screening_signals(
    *,
    session_id: str,
    surgeon_id: str,
    thresholds: ChironThresholdsConfig,
    fatigue_verdict: SignalVerdict | None,
    stress_verdict: SignalVerdict | None,
    vitals_verdict: SignalVerdict | None,
    tremor_verdict: SignalVerdict | None,
) -> AssessmentResult:
    """Combine all 4 independent signal verdicts using transparent YAML fusion rules."""
    fcfg = thresholds.fusion
    weights = fcfg.weights

    verdict_map = {
        "fatigue": fatigue_verdict or _missing_verdict("fatigue", "not captured"),
        "stress": stress_verdict or _missing_verdict("stress", "not captured"),
        "vitals": vitals_verdict or _missing_verdict("vitals", "not captured"),
        "tremor": tremor_verdict or _missing_verdict("tremor", "not captured"),
    }
    ordered_verdicts = [verdict_map[name] for name in _CANONICAL_SIGNAL_NAMES]

    weighted_sum = (
        weights.fatigue * verdict_map["fatigue"].score
        + weights.stress * verdict_map["stress"].score
        + weights.vitals * verdict_map["vitals"].score
        + weights.tremor * verdict_map["tremor"].score
    )
    composite_score = round(float(max(0.0, min(1.0, weighted_sum))), 4)

    reasons: list[str] = []
    uncertain_or_missing = 0
    for verdict in ordered_verdicts:
        for reason in verdict.reasons:
            reasons.append(f"[{verdict.signal_name.upper()} - {verdict.status.value}] {reason}")
        if verdict.status in (SignalStatus.UNCERTAIN, SignalStatus.MISSING):
            uncertain_or_missing += 1

    critical_vitals_breach = (
        fcfg.hard_unfit_on_critical_vitals and verdict_map["vitals"].status == SignalStatus.FAIL
    )
    critical_tremor_breach = verdict_map["tremor"].status == SignalStatus.FAIL
    critical_fatigue_breach = verdict_map["fatigue"].status == SignalStatus.FAIL
    any_fail = any(v.status == SignalStatus.FAIL for v in ordered_verdicts)
    any_warn = any(v.status == SignalStatus.WARN for v in ordered_verdicts)

    if (
        composite_score >= fcfg.unfit_score_threshold
        or critical_vitals_breach
        or critical_tremor_breach
        or critical_fatigue_breach
    ):
        readiness = ReadinessState.UNFIT
        retest_sec = None
        reasons.append(
            f"[FUSION] UNFIT triggered (score={composite_score:.3f}, "
            f"critical_vitals={critical_vitals_breach}, tremor_fail={critical_tremor_breach}, "
            f"fatigue_fail={critical_fatigue_breach})."
        )
    elif (
        composite_score >= fcfg.caution_score_threshold
        or any_warn
        or any_fail
        or uncertain_or_missing >= fcfg.max_uncertain_before_caution
    ):
        readiness = ReadinessState.CAUTION
        retest_sec = int(thresholds.assessment.retest_cooldown_sec)
        if uncertain_or_missing >= fcfg.max_uncertain_before_caution:
            reasons.append(
                f"[FUSION] {uncertain_or_missing} missing/uncertain signal(s) flagged — "
                f"automatic CAUTION & re-test after {retest_sec}s cooldown."
            )
    else:
        readiness = ReadinessState.FIT
        retest_sec = None

    return AssessmentResult(
        session_id=session_id,
        surgeon_id=surgeon_id,
        readiness=readiness,
        composite_score=composite_score,
        verdicts=ordered_verdicts,
        reasons=reasons,
        retest_recommended_sec=retest_sec,
        created_at_utc=utc_now(),
    )
