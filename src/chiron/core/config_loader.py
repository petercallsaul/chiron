"""Strict loaders and validators for Chiron threshold, pinout, and calibration configs."""

import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, ValidationError, model_validator


class ConfigError(Exception):
    """Raised when a required Chiron configuration file is missing or invalid."""


class SamplingRatesConfig(BaseModel):
    mpu6050: float = Field(gt=0.0)
    max30102: float = Field(gt=0.0)
    ecg: float = Field(gt=0.0)
    max30205: float = Field(gt=0.0)
    camera: float = Field(gt=0.0)


class AssessmentTimingConfig(BaseModel):
    max_duration_sec: int = Field(gt=0, le=90)
    consent_timeout_sec: int = Field(gt=0)
    baseline_sec: int = Field(gt=0)
    tremor_sec: int = Field(gt=0)
    alertness_sec: int = Field(gt=0)
    retest_cooldown_sec: int = Field(ge=0)
    sampling_rates_hz: SamplingRatesConfig


class QualityGateConfig(BaseModel):
    min_luma: float = Field(ge=0.0, le=255.0)
    max_luma: float = Field(ge=0.0, le=255.0)
    max_yaw_deg: float = Field(gt=0.0)
    max_pitch_deg: float = Field(gt=0.0)
    max_roll_deg: float = Field(gt=0.0)
    max_motion_px: float = Field(gt=0.0)
    min_face_confidence: float = Field(ge=0.0, le=1.0)


class EyeAlertnessConfig(BaseModel):
    ear_closed_threshold: float = Field(gt=0.0, lt=1.0)
    perclos_caution_pct: float = Field(ge=0.0, le=100.0)
    perclos_unfit_pct: float = Field(ge=0.0, le=100.0)
    mar_yawn_threshold: float = Field(gt=0.0)
    yawn_min_duration_sec: float = Field(gt=0.0)
    yawns_caution_count: int = Field(ge=1)
    yawns_unfit_count: int = Field(ge=1)
    head_droop_pitch_deg: float = Field(gt=0.0)
    chin_nose_ratio_min: float = Field(gt=0.0)


class VitalsThresholdConfig(BaseModel):
    hr_min_bpm: float = Field(gt=0.0)
    hr_caution_high_bpm: float = Field(gt=0.0)
    hr_max_bpm: float = Field(gt=0.0)
    spo2_min_pct: float = Field(ge=50.0, le=100.0)
    spo2_unfit_pct: float = Field(ge=50.0, le=100.0)
    skin_temp_min_c: float
    skin_temp_caution_high_c: float
    skin_temp_max_c: float


class StressThresholdConfig(BaseModel):
    hrv_caution_ms: float = Field(ge=0.0)
    hrv_unfit_ms: float = Field(ge=0.0)
    classifier_caution_prob: float = Field(ge=0.0, le=1.0)
    classifier_unfit_prob: float = Field(ge=0.0, le=1.0)


class TremorThresholdConfig(BaseModel):
    band_hz: tuple[float, float]
    gyro_power_caution: float = Field(ge=0.0)
    gyro_power_unfit: float = Field(ge=0.0)
    camera_energy_caution: float = Field(ge=0.0)
    camera_energy_unfit: float = Field(ge=0.0)
    cross_check_margin: float = Field(ge=0.0)


class RppgConfig(BaseModel):
    enabled: bool = False
    method: str = Field(pattern="^(POS|CHROM)$")
    cross_check_margin_bpm: float = Field(gt=0.0)


class FusionWeightsConfig(BaseModel):
    fatigue: float = Field(ge=0.0, le=1.0)
    stress: float = Field(ge=0.0, le=1.0)
    vitals: float = Field(ge=0.0, le=1.0)
    tremor: float = Field(ge=0.0, le=1.0)

    @model_validator(mode="after")
    def _validate_sum(self) -> "FusionWeightsConfig":
        total = self.fatigue + self.stress + self.vitals + self.tremor
        if abs(total - 1.0) > 1e-6:
            raise ValueError(f"Fusion weights must sum to 1.0, got {total:.6f}")
        return self


class FusionConfig(BaseModel):
    weights: FusionWeightsConfig
    caution_score_threshold: float = Field(ge=0.0, le=1.0)
    unfit_score_threshold: float = Field(ge=0.0, le=1.0)
    max_uncertain_before_caution: int = Field(ge=0)
    hard_unfit_on_critical_vitals: bool = True


class ChironThresholdsConfig(BaseModel):
    schema_version: str
    assessment: AssessmentTimingConfig
    quality_gate: QualityGateConfig
    eye_alertness: EyeAlertnessConfig
    vitals: VitalsThresholdConfig
    stress: StressThresholdConfig
    tremor: TremorThresholdConfig
    rppg: RppgConfig
    fusion: FusionConfig


class I2CPinsConfig(BaseModel):
    i2c_sda_gpio: int
    i2c_scl_gpio: int
    ad8232_lo_plus_gpio: int = 17
    ad8232_lo_minus_gpio: int = 27


class MPU6050PinConfig(BaseModel):
    address: str
    sample_rate_hz: float
    gyro_range_dps: int
    accel_range_g: int


class MAX30102PinConfig(BaseModel):
    address: str
    sample_rate_hz: float
    led_brightness: int


class ADS1115ECGPinConfig(BaseModel):
    address: str
    channel: int
    gain: int
    sample_rate_hz: float
    vref_v: float
    midrail_v: float
    ad8232_gain_v_per_mv: float


class MAX30205PinConfig(BaseModel):
    address: str
    sample_rate_hz: float


class MLX90614PinConfig(BaseModel):
    address: str
    sample_rate_hz: float


class DevicesPinConfig(BaseModel):
    mpu6050: MPU6050PinConfig
    max30102: MAX30102PinConfig
    ads1115_ecg: ADS1115ECGPinConfig
    max30205: MAX30205PinConfig
    mlx90614: MLX90614PinConfig | None = None


class CameraHardwareConfig(BaseModel):
    preferred_backend: str
    device_index: int
    width: int
    height: int
    fps: int


class HardwarePinsConfig(BaseModel):
    platform: str
    i2c_bus: int
    pins: I2CPinsConfig
    devices: DevicesPinConfig
    camera: CameraHardwareConfig


class OffsetValues(BaseModel):
    hr_bpm_offset: float = 0.0
    spo2_pct_offset: float = 0.0
    skin_temp_c_offset: float = 0.0
    ecg_mv_offset: float = 0.0
    gyro_bias_dps: list[float] = Field(
        default_factory=lambda: [0.0, 0.0, 0.0],
        min_length=3,
        max_length=3,
    )
    accel_bias_g: list[float] = Field(
        default_factory=lambda: [0.0, 0.0, 0.0],
        min_length=3,
        max_length=3,
    )


class CalibrationOffsets(BaseModel):
    schema_version: str = "1.0"
    calibrated_at_utc: datetime | None = None
    reference_device: str = "uncalibrated_default"
    offsets: OffsetValues = Field(default_factory=OffsetValues)


def _load_yaml_dict(path: Path | str) -> dict:
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Configuration file not found: {p}")
    try:
        raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {p}: {exc}") from exc
    if not isinstance(raw, dict):
        raise ConfigError(f"Expected mapping in YAML file {p}")
    return raw


def load_thresholds_config(path: Path | str) -> ChironThresholdsConfig:
    """Load and strictly validate config/chiron_thresholds.yaml."""
    raw = _load_yaml_dict(path)
    try:
        return ChironThresholdsConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"Invalid thresholds configuration in {path}: {exc}") from exc


def load_hardware_pins_config(path: Path | str) -> HardwarePinsConfig:
    """Load and strictly validate config/hardware_pins.yaml."""
    raw = _load_yaml_dict(path)
    try:
        return HardwarePinsConfig.model_validate(raw)
    except ValidationError as exc:
        raise ConfigError(f"Invalid hardware pins configuration in {path}: {exc}") from exc


def load_calibration_offsets(path: Path | str) -> CalibrationOffsets:
    """Load per-sensor calibration offsets from JSON."""
    p = Path(path)
    if not p.exists():
        raise ConfigError(f"Calibration file not found: {p}")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        return CalibrationOffsets.model_validate(raw)
    except (json.JSONDecodeError, ValidationError) as exc:
        raise ConfigError(f"Invalid calibration JSON in {p}: {exc}") from exc


def save_calibration_offsets(offsets: CalibrationOffsets, path: Path | str) -> None:
    """Persist per-sensor calibration offsets atomically to JSON."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = offsets.model_dump(mode="json")
    content = json.dumps(payload, indent=2) + "\n"
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            "w", dir=p.parent, delete=False, encoding="utf-8"
        ) as tmp:
            tmp.write(content)
            tmp.flush()
            os.fsync(tmp.fileno())
            tmp_path = Path(tmp.name)
        os.replace(tmp_path, p)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            tmp_path.unlink(missing_ok=True)
        raise
