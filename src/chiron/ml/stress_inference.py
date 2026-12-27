"""Pi runtime wrapper for WESAD binary stress inference with AD8232 ECG HRV fallback."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import joblib
import numpy as np
from pydantic import BaseModel, Field

from chiron.core.config_loader import StressThresholdConfig
from chiron.core.paths import resolve_resource_root
from chiron.core.schemas import SignalStatus, VitalsReading
from chiron.ml.stress_pipeline import extract_stress_window_features


class StressPrediction(BaseModel):
    """Binary acute-stress prediction emitted toward Chiron fusion."""

    status: SignalStatus
    label: str  # "non_stress" | "stress"
    stress_prob: float = Field(ge=0.0, le=1.0)
    used_fallback_heuristic: bool = False
    reasons: list[str] = Field(default_factory=list)


def _default_stress_thresholds() -> StressThresholdConfig:
    return StressThresholdConfig(
        hrv_caution_ms=42.0,
        hrv_unfit_ms=25.0,
        classifier_caution_prob=0.55,
        classifier_unfit_prob=0.75,
    )


class StressClassifier:
    """Loads compact WESAD `.joblib` model and scores 30 s Chiron wrist signals."""

    def __init__(
        self,
        model_path: Path | None = None,
        *,
        strict: bool = False,
    ) -> None:
        repo_root = resolve_resource_root()
        self._model_path = model_path or (repo_root / "models" / "stress_model.joblib")
        self._bundle: dict[str, Any] | None = None
        if self._model_path.exists():
            self._bundle = joblib.load(self._model_path)
        elif strict:
            raise FileNotFoundError(
                f"Trained stress model artifact not found at {self._model_path}"
            )

    @property
    def has_trained_model(self) -> bool:
        return self._bundle is not None

    @staticmethod
    def _status_from_prob(prob: float, cfg: StressThresholdConfig) -> tuple[SignalStatus, str]:
        if prob >= cfg.classifier_unfit_prob:
            return SignalStatus.FAIL, "stress"
        if prob >= cfg.classifier_caution_prob:
            return SignalStatus.WARN, "stress"
        return SignalStatus.OK, "non_stress"

    def predict_from_windows(
        self,
        *,
        bvp_or_ir: np.ndarray,
        bvp_fs_hz: float = 100.0,
        ecg_mv: np.ndarray,
        ecg_fs_hz: float = 125.0,
        temp_c: np.ndarray,
        temp_fs_hz: float = 5.0,
        acc_g: np.ndarray,
        acc_fs_hz: float = 100.0,
        thresholds: StressThresholdConfig | None = None,
    ) -> StressPrediction:
        cfg = thresholds or _default_stress_thresholds()
        feats = extract_stress_window_features(
            bvp_or_ir=bvp_or_ir,
            bvp_fs_hz=bvp_fs_hz,
            ecg_mv=ecg_mv,
            ecg_fs_hz=ecg_fs_hz,
            temp_c=temp_c,
            temp_fs_hz=temp_fs_hz,
            acc_g=acc_g,
            acc_fs_hz=acc_fs_hz,
        )
        if self._bundle is not None:
            model = self._bundle["model"]
            probs = model.predict_proba(feats.reshape(1, -1))[0]
            classes = [int(c) for c in model.classes_]
            stress_idx = classes.index(1) if 1 in classes else len(classes) - 1
            stress_prob = float(max(0.0, min(1.0, probs[stress_idx])))
            status, label = self._status_from_prob(stress_prob, cfg)
            reasons = [
                f"ECG/BVP autonomic stress probability {stress_prob:.1%} "
                f"(RMSSD HRV={feats[5]:.1f} ms, est ECG HR={feats[4]:.1f} bpm)"
            ]
            return StressPrediction(
                status=status,
                label=label,
                stress_prob=round(stress_prob, 4),
                used_fallback_heuristic=False,
                reasons=reasons,
            )

        rmssd_ms = float(feats[5])
        return self._hrv_heuristic(rmssd_ms, cfg)

    @staticmethod
    def _hrv_heuristic(hrv_ms: float, cfg: StressThresholdConfig) -> StressPrediction:
        if hrv_ms <= cfg.hrv_unfit_ms:
            return StressPrediction(
                status=SignalStatus.FAIL,
                label="stress",
                stress_prob=0.85,
                used_fallback_heuristic=True,
                reasons=[
                    f"Low cardiac HRV ({hrv_ms:.1f} <= "
                    f"{cfg.hrv_unfit_ms:.1f} ms; AD8232 heuristic fallback)"
                ],
            )
        if hrv_ms <= cfg.hrv_caution_ms:
            return StressPrediction(
                status=SignalStatus.WARN,
                label="stress",
                stress_prob=0.62,
                used_fallback_heuristic=True,
                reasons=[
                    f"Reduced cardiac HRV ({hrv_ms:.1f} <= "
                    f"{cfg.hrv_caution_ms:.1f} ms; AD8232 heuristic fallback)"
                ],
            )
        return StressPrediction(
            status=SignalStatus.OK,
            label="non_stress",
            stress_prob=0.18,
            used_fallback_heuristic=True,
            reasons=[f"Cardiac HRV nominal ({hrv_ms:.1f} ms; AD8232 heuristic fallback)"],
        )

    def predict_from_vitals(
        self,
        vitals: VitalsReading,
        thresholds: StressThresholdConfig | None = None,
    ) -> StressPrediction:
        """Fast single-snapshot stress check using AD8232 HRV threshold rules."""
        cfg = thresholds or _default_stress_thresholds()
        if vitals.ecg_hrv_ms is None:
            return StressPrediction(
                status=SignalStatus.UNCERTAIN,
                label="unknown",
                stress_prob=0.0,
                used_fallback_heuristic=True,
                reasons=["Cardiac HRV not measured"],
            )
        return self._hrv_heuristic(vitals.ecg_hrv_ms, cfg)
