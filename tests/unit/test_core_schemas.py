from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from chiron.core.schemas import (
    AssessmentResult,
    AssessmentSession,
    AssessmentStage,
    MockProfile,
    QualityGateStatus,
    ReadinessState,
    SensorSample,
    SensorType,
    SignalStatus,
    SignalVerdict,
    TelemetryFrame,
    TremorResult,
    VitalsReading,
)


def test_canonical_enums():
    assert {s.value for s in ReadinessState} == {"FIT", "CAUTION", "UNFIT"}
    assert {s.value for s in SignalStatus} == {"OK", "WARN", "FAIL", "UNCERTAIN", "MISSING"}
    assert {s.value for s in SensorType} == {"MPU6050", "MAX30102", "ADS1115_ECG", "MAX30205"}
    assert AssessmentStage.CONSENT.value == "CONSENT"
    assert MockProfile.FIT.value == "fit"


def test_assessment_result_round_trip_and_bounds():
    verdict = SignalVerdict(
        signal_name="fatigue",
        status=SignalStatus.WARN,
        score=0.45,
        reasons=["PERCLOS elevated at 19%"],
        metrics={"perclos_pct": 19.0},
    )
    result = AssessmentResult(
        session_id="sess-001",
        surgeon_id="surg-42",
        readiness=ReadinessState.CAUTION,
        composite_score=0.45,
        verdicts=[verdict],
        reasons=["Fatigue borderline: PERCLOS 19%"],
        retest_recommended_sec=900,
        replacement_surgeon_id=None,
        created_at_utc=datetime(2026, 11, 11, 10, 0, tzinfo=UTC),
    )
    dumped = result.model_dump(mode="json")
    restored = AssessmentResult.model_validate(dumped)
    assert restored.readiness == ReadinessState.CAUTION
    assert restored.retest_recommended_sec == 900

    with pytest.raises(ValidationError):
        AssessmentResult(
            session_id="sess-bad",
            surgeon_id="surg-42",
            readiness=ReadinessState.FIT,
            composite_score=1.5,
            verdicts=[],
            reasons=[],
        )


def test_tremor_and_telemetry_contracts():
    tremor = TremorResult(
        gyro_band_power=0.18,
        camera_band_energy=0.02,
        dominant_freq_hz=6.1,
        disagreement_delta=0.16,
        status=SignalStatus.UNCERTAIN,
        retest_required=True,
    )
    assert tremor.retest_required is True

    sample = SensorSample(
        sensor_type=SensorType.MAX30102,
        timestamp_utc=datetime(2026, 11, 11, 10, 0, tzinfo=UTC),
        values={"hr_bpm": 72.0, "spo2_pct": 98.5},
        quality_ok=True,
        source="mock",
    )
    assert sample.values["hr_bpm"] == pytest.approx(72.0)

    session = AssessmentSession(
        session_id="sess-002",
        surgeon_id="surg-1",
        stage=AssessmentStage.BASELINE,
        consent_accepted=True,
        started_at_utc=datetime(2026, 11, 11, 10, 0, tzinfo=UTC),
        elapsed_sec=12.5,
        mock_profile=MockProfile.FIT,
    )
    assert session.consent_accepted is True

    frame = TelemetryFrame(
        session_id="sess-002",
        stage=AssessmentStage.BASELINE,
        vitals=VitalsReading(
            hr_bpm=70.0,
            spo2_pct=98.0,
            skin_temp_c=36.4,
            ecg_mv=0.85,
            ecg_hrv_ms=54.0,
            timestamp_utc=datetime(2026, 11, 11, 10, 0, tzinfo=UTC),
        ),
        gyro_dps=(0.1, -0.2, 0.05),
        quality_gate=QualityGateStatus(
            passed=True,
            face_detected=True,
            luma=132.0,
            yaw_deg=1.5,
            pitch_deg=-1.0,
            roll_deg=0.5,
            motion_px=1.2,
            guidance_messages=[],
        ),
        mock_profile=MockProfile.FIT,
        timestamp_utc=datetime(2026, 11, 11, 10, 0, tzinfo=UTC),
    )
    assert len(frame.gyro_dps) == 3
