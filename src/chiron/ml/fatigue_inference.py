"""Pi runtime wrapper for UTA-RLDD fatigue inference with explicit heuristic fallback."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

# Ensure sklearn internal loss module compatibility across versions/pickles
try:
    import sklearn._loss._loss as _sklearn_loss_loss
    sys.modules.setdefault("_loss", _sklearn_loss_loss)
except Exception:
    pass

import joblib
from pydantic import BaseModel, Field

from chiron.core.config_loader import EyeAlertnessConfig
from chiron.core.paths import resolve_resource_root
from chiron.core.schemas import EyeAlertnessFeatures, SignalStatus
from chiron.ml.fatigue_pipeline import eye_features_to_vector


class FatiguePrediction(BaseModel):
    """Fatigue classifier prediction emitted toward Chiron fusion and explainability logs."""

    status: SignalStatus
    label: str
    fatigue_prob: float = Field(ge=0.0, le=1.0)
    probabilities: dict[str, float] = Field(default_factory=dict)
    model_mode: str
    used_fallback_heuristic: bool = False
    reasons: list[str] = Field(default_factory=list)


class FatigueClassifier:
    """Loads compact `.joblib` UTA-RLDD fatigue bundle or safely flags threshold fallback."""

    def __init__(
        self,
        model_path: Path | str | None = None,
        *,
        strict: bool = False,
    ) -> None:
        repo_root = resolve_resource_root()
        default_model = repo_root / "models" / "fatigue_model.joblib"
        self._model_path = Path(model_path) if model_path is not None else default_model
        self._bundle: dict[str, Any] | None = None
        if self._model_path.exists():
            self._bundle = joblib.load(self._model_path)
        elif strict:
            raise FileNotFoundError(
                f"Trained fatigue model artifact not found at {self._model_path}"
            )

    @property
    def has_trained_model(self) -> bool:
        return self._bundle is not None

    @staticmethod
    def _is_head_droop(
        features: EyeAlertnessFeatures,
        cfg: EyeAlertnessConfig,
    ) -> bool:
        """Clinical head droop & postural microsleep nod-off detection.

        Head droop represents sagittal plane neck flexion (chin tilting toward chest).
        Normal upright gaze is within ~0° to 10° pitch.
        True head droop requires:
        1. 3D head pitch tilting downward beyond droop threshold (>= 18.0 deg), OR
        2. Corroborated forward sag: downward pitch (>= 12.0 deg) combined with
           vertical facial foreshortening (chin_nose_ratio < chin_nose_ratio_min).
        An upright clinician (pitch < 12.0 deg) cannot have head droop regardless
        of individual facial morphology (round jaw, wide eyes, or glasses).
        """
        if abs(features.head_pitch_deg) >= cfg.head_droop_pitch_deg:
            return True
        if (
            features.head_pitch_deg >= 12.0
            and features.chin_nose_ratio < cfg.chin_nose_ratio_min
        ):
            return True
        return False

    @classmethod
    def _explain_features(
        cls,
        features: EyeAlertnessFeatures,
        cfg: EyeAlertnessConfig,
    ) -> list[str]:
        reasons: list[str] = []
        if features.perclos_pct >= cfg.perclos_unfit_pct:
            reasons.append(
                f"PERCLOS eyelid closure critical "
                f"({features.perclos_pct:.1f}% >= {cfg.perclos_unfit_pct:.0f}%)"
            )
        elif features.perclos_pct >= cfg.perclos_caution_pct:
            reasons.append(
                f"PERCLOS elevated ({features.perclos_pct:.1f}% >= {cfg.perclos_caution_pct:.0f}%)"
            )
        if features.yawn_count >= cfg.yawns_unfit_count:
            reasons.append(f"Frequent yawning detected ({features.yawn_count} yawns)")
        elif features.yawn_count >= cfg.yawns_caution_count:
            reasons.append(f"Repeated yawning detected ({features.yawn_count} yawns)")
        if cls._is_head_droop(features, cfg):
            reasons.append(
                f"Head droop detected (pitch={features.head_pitch_deg:.1f} deg, "
                f"chin/nose={features.chin_nose_ratio:.2f})"
            )
        return reasons

    def predict(
        self,
        features: EyeAlertnessFeatures,
        thresholds: EyeAlertnessConfig | None = None,
    ) -> FatiguePrediction:
        cfg = thresholds or EyeAlertnessConfig(
            ear_closed_threshold=0.19,
            perclos_caution_pct=15.0,
            perclos_unfit_pct=30.0,
            mar_yawn_threshold=0.65,
            yawn_min_duration_sec=1.0,
            yawns_caution_count=2,
            yawns_unfit_count=4,
            head_droop_pitch_deg=18.0,
            chin_nose_ratio_min=0.70,
        )
        reasons = self._explain_features(features, cfg)

        if self._bundle is not None:
            model = self._bundle["model"]
            class_names: list[str] = list(self._bundle["class_names"])
            mode: str = str(self._bundle["mode"])
            vec = eye_features_to_vector(features).reshape(1, -1)
            probs_arr = model.predict_proba(vec)[0]
            classes = [int(c) for c in model.classes_]
            prob_map: dict[str, float] = {}
            for cls_idx, prob in zip(classes, probs_arr, strict=True):
                name = class_names[cls_idx] if cls_idx < len(class_names) else str(cls_idx)
                prob_map[name] = round(float(prob), 4)

            p_alert = float(prob_map.get("alert", 0.0))
            fatigue_prob = float(max(0.0, min(1.0, 1.0 - p_alert)))
            pred_idx = int(model.predict(vec)[0])
            pred_label = class_names[pred_idx] if pred_idx < len(class_names) else str(pred_idx)

            is_droop = self._is_head_droop(features, cfg)
            is_severe = (
                features.perclos_pct >= cfg.perclos_unfit_pct
                or features.yawn_count >= cfg.yawns_unfit_count
            )
            is_moderate_fatigue = (
                features.perclos_pct >= cfg.perclos_caution_pct
                or features.yawn_count >= cfg.yawns_caution_count
                or is_droop
            )
            # Clinical physiological guardrail:
            # If physiological biomarkers are nominal (PERCLOS < caution, no frequent yawns, no droop),
            # the clinician is alert. Natural facial variation or glasses must not produce false UNFIT/WARN.
            is_physiologically_alert = (
                features.perclos_pct < cfg.perclos_caution_pct
                and features.yawn_count < cfg.yawns_caution_count
                and not is_droop
            )

            if is_severe:
                status = SignalStatus.FAIL
                pred_label = "drowsy"
            elif is_physiologically_alert:
                status = SignalStatus.OK
                pred_label = "alert"
                fatigue_prob = min(fatigue_prob, 0.25)
                reasons = ["Eye closure, yawns, and head posture nominal"]
            elif is_moderate_fatigue or pred_label in ("drowsy", "not_alert") or fatigue_prob >= 0.70:
                status = SignalStatus.WARN
                pred_label = "low_vigilance" if mode == "three_class" else "not_alert"
            else:
                status = SignalStatus.OK

            if not reasons and status != SignalStatus.OK:
                reasons.append(f"Fatigue classifier predicted '{pred_label}' ({fatigue_prob:.0%})")
            elif status == SignalStatus.OK and not reasons:
                reasons.append("Eye closure, yawns, and head posture nominal")

            return FatiguePrediction(
                status=status,
                label=pred_label,
                fatigue_prob=round(fatigue_prob, 4),
                probabilities=prob_map,
                model_mode=mode,
                used_fallback_heuristic=False,
                reasons=reasons,
            )

        # Un-trained heuristic rule fallback (explicitly flagged until model is trained/deployed)
        is_droop = self._is_head_droop(features, cfg)
        severe = (
            features.perclos_pct >= cfg.perclos_unfit_pct
            or features.yawn_count >= cfg.yawns_unfit_count
        )
        moderate = (
            features.perclos_pct >= cfg.perclos_caution_pct
            or features.yawn_count >= cfg.yawns_caution_count
            or is_droop
        )
        if severe:
            status = SignalStatus.FAIL
            label = "drowsy"
            fatigue_prob = 0.85
        elif moderate:
            status = SignalStatus.WARN
            label = "low_vigilance"
            fatigue_prob = 0.55
        else:
            status = SignalStatus.OK
            label = "alert"
            fatigue_prob = 0.12
            reasons = ["Eye closure, yawns, and head posture nominal (heuristic fallback)"]

        return FatiguePrediction(
            status=status,
            label=label,
            fatigue_prob=fatigue_prob,
            probabilities={},
            model_mode="heuristic_fallback",
            used_fallback_heuristic=True,
            reasons=reasons,
        )
