"""Canonical Pydantic v2 data transfer objects and enums for Chiron."""

from datetime import UTC, datetime
from enum import Enum

from pydantic import BaseModel, Field


class ReadinessState(str, Enum):
    FIT = "FIT"
    CAUTION = "CAUTION"
    UNFIT = "UNFIT"


class SignalStatus(str, Enum):
    OK = "OK"
    WARN = "WARN"
    FAIL = "FAIL"
    UNCERTAIN = "UNCERTAIN"
    MISSING = "MISSING"


class SensorType(str, Enum):
    MPU6050 = "MPU6050"
    MAX30102 = "MAX30102"
    ADS1115_ECG = "ADS1115_ECG"
    MAX30205 = "MAX30205"


class AssessmentStage(str, Enum):
    IDLE = "IDLE"
    CONSENT = "CONSENT"
    QUALITY_GATE = "QUALITY_GATE"
    BASELINE = "BASELINE"
    TREMOR = "TREMOR"
    ALERTNESS = "ALERTNESS"
    RESULT = "RESULT"
    ABORTED = "ABORTED"


class MockProfile(str, Enum):
    FIT = "fit"
    CAUTION_FATIGUE = "caution_fatigue"
    UNFIT_TREMOR = "unfit_tremor"
    UNFIT_VITALS = "unfit_vitals"
    UNCERTAIN = "uncertain"


class CameraDefect(str, Enum):
    NONE = "none"
    DARK = "dark"
    NO_FACE = "no_face"
    TILTED = "tilted"
    HIGH_MOTION = "high_motion"


def utc_now() -> datetime:
    """Return timezone-aware current UTC timestamp."""
    return datetime.now(UTC)


class SensorSample(BaseModel):
    sensor_type: SensorType
    timestamp_utc: datetime = Field(default_factory=utc_now)
    values: dict[str, float]
    quality_ok: bool = True
    source: str = "mock"


class VitalsReading(BaseModel):
    """One vitals snapshot. None means "not measured" and must never be shown as a number."""

    hr_bpm: float | None = Field(default=None, ge=0.0, le=260.0)
    spo2_pct: float | None = Field(default=None, ge=0.0, le=100.0)
    skin_temp_c: float | None = Field(default=None, ge=15.0, le=45.0)
    ecg_mv: float | None = Field(default=None, ge=-20.0, le=20.0)
    ecg_hrv_ms: float | None = Field(default=None, ge=0.0, le=300.0)
    timestamp_utc: datetime = Field(default_factory=utc_now)


class QualityGateStatus(BaseModel):
    passed: bool
    face_detected: bool
    luma: float = Field(ge=0.0, le=255.0)
    yaw_deg: float
    pitch_deg: float
    roll_deg: float
    motion_px: float = Field(ge=0.0)
    guidance_messages: list[str] = Field(default_factory=list)


class EyeAlertnessFeatures(BaseModel):
    ear: float = Field(ge=0.0, le=1.0)
    blink_rate_bpm: float = Field(ge=0.0)
    perclos_pct: float = Field(ge=0.0, le=100.0)
    mar: float = Field(ge=0.0, le=2.0)
    yawn_count: int = Field(ge=0)
    head_pitch_deg: float
    chin_nose_ratio: float = Field(ge=0.0)


class TremorResult(BaseModel):
    gyro_band_power: float = Field(ge=0.0)
    camera_band_energy: float = Field(ge=0.0)
    dominant_freq_hz: float = Field(ge=0.0)
    disagreement_delta: float = Field(ge=0.0)
    status: SignalStatus
    retest_required: bool = False


class SignalVerdict(BaseModel):
    signal_name: str
    status: SignalStatus
    score: float = Field(ge=0.0, le=1.0)
    reasons: list[str] = Field(default_factory=list)
    metrics: dict[str, float] = Field(default_factory=dict)


class AssessmentResult(BaseModel):
    session_id: str
    surgeon_id: str
    readiness: ReadinessState
    composite_score: float = Field(ge=0.0, le=1.0)
    verdicts: list[SignalVerdict] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    retest_recommended_sec: int | None = Field(default=None, ge=0)
    replacement_surgeon_id: str | None = None
    replacement_surgeon_name: str | None = None
    created_at_utc: datetime = Field(default_factory=utc_now)


class AssessmentSession(BaseModel):
    session_id: str
    surgeon_id: str
    stage: AssessmentStage
    consent_accepted: bool = False
    started_at_utc: datetime = Field(default_factory=utc_now)
    elapsed_sec: float = Field(default=0.0, ge=0.0)
    stage_elapsed_sec: float = Field(default=0.0, ge=0.0)
    stage_duration_sec: float = Field(default=0.0, ge=0.0)
    mock_profile: MockProfile = MockProfile.FIT
    quality_gate: QualityGateStatus | None = None
    result: AssessmentResult | None = None


class TelemetryFrame(BaseModel):
    session_id: str | None = None
    stage: AssessmentStage
    session_elapsed_sec: float = Field(default=0.0, ge=0.0)
    stage_elapsed_sec: float = Field(default=0.0, ge=0.0)
    stage_duration_sec: float = Field(default=0.0, ge=0.0)
    vitals: VitalsReading
    gyro_dps: tuple[float, float, float] | None = None
    accel_g: tuple[float, float, float] | None = None
    leads_status: str = "unknown"
    quality_gate: QualityGateStatus
    mock_profile: MockProfile = MockProfile.FIT
    ear: float | None = None
    mar: float | None = None
    perclos_pct: float | None = None
    head_pitch_deg: float | None = None
    hand_detected: bool | None = None
    rppg_hr_bpm: float | None = None
    camera_mode: str = "mock"
    camera_ready: bool = True
    sensor_mode: str = "mock"
    timestamp_utc: datetime = Field(default_factory=utc_now)


class SurgeonProfile(BaseModel):
    surgeon_id: str
    display_name: str
    specialty: str = "general"
    role: str = "surgeon"  # "surgeon" | "supervisor" | "admin"
    email: str = ""
    fcm_tokens: list[str] = Field(default_factory=list)


class RosterEntry(BaseModel):
    roster_id: str
    surgeon_id: str
    display_name: str = ""
    specialty: str = "general"
    shift_start_utc: datetime
    shift_end_utc: datetime
    available: bool = True


class AlertRecord(BaseModel):
    alert_id: str
    session_id: str
    surgeon_id: str
    readiness: ReadinessState
    reasons: list[str] = Field(default_factory=list)
    replacement_surgeon_id: str | None = None
    replacement_surgeon_name: str | None = None
    acknowledged: bool = False
    acknowledged_by: str | None = None
    acknowledged_at_utc: datetime | None = None
    fcm_dispatched: bool = False
    email_dispatched: bool = False
    created_at_utc: datetime = Field(default_factory=utc_now)
