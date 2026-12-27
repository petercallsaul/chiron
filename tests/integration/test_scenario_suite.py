"""Integration test suite: verify Chiron outputs change as inputs change across scenarios."""

from __future__ import annotations

import shutil
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import yaml
from fastapi.testclient import TestClient

from chiron.api.server import create_app
from chiron.camera.face_metrics import (
    LEFT_EYE_IDX,
    MOUTH_OUTER_IDX,
    RIGHT_EYE_IDX,
    FaceAlertnessPipeline,
    FaceLandmarkResult,
)
from chiron.camera.hands_tremor import HandLandmarkResult, HandsTremorPipeline
from chiron.camera.interfaces import CameraFrame
from chiron.camera.rppg import generate_synthetic_face_rppg_sequence
from chiron.core.config_loader import ChironThresholdsConfig
from chiron.core.schemas import CameraDefect
from scripts.run_scenarios import (
    ScenarioResult,
    execute_scenario,
    run_all_scenarios,
)


@pytest.fixture
def test_client(tmp_path: Path, config_dir: Path) -> Iterator[TestClient]:
    app = create_app(
        config_dir=config_dir,
        db_path=tmp_path / "scenario_test.db",
        mode="mock",
    )
    with TestClient(app) as client:
        yield client


def test_scenario_nominal_fit(test_client: TestClient):
    res = execute_scenario(test_client, scenario_key="nominal_fit")
    assert isinstance(res, ScenarioResult)
    assert res.passed is True
    assert res.actual_readiness == "FIT"
    assert res.replacement_surgeon_id is None


def test_scenario_fatigue_caution(test_client: TestClient):
    res = execute_scenario(test_client, scenario_key="fatigue_caution")
    assert isinstance(res, ScenarioResult)
    assert res.passed is True
    assert res.actual_readiness == "CAUTION"
    assert res.retest_recommended_sec == 900


def test_scenario_tremor_unfit(test_client: TestClient):
    res = execute_scenario(test_client, scenario_key="tremor_unfit")
    assert isinstance(res, ScenarioResult)
    assert res.passed is True
    assert res.actual_readiness == "UNFIT"
    assert res.replacement_surgeon_id is not None


def test_scenario_vitals_unfit(test_client: TestClient):
    res = execute_scenario(test_client, scenario_key="vitals_unfit")
    assert isinstance(res, ScenarioResult)
    assert res.passed is True
    assert res.actual_readiness == "UNFIT"
    assert any("hypoxemia" in r.lower() or "tachycardia" in r.lower() for r in res.reasons)


def test_scenario_sensor_uncertain(test_client: TestClient):
    res = execute_scenario(test_client, scenario_key="sensor_uncertain")
    assert isinstance(res, ScenarioResult)
    assert res.passed is True
    assert res.actual_readiness in ("CAUTION", "UNCERTAIN")
    assert any("uncertain" in r.lower() for r in res.reasons)


def test_scenario_quality_gate_recovery(test_client: TestClient):
    res = execute_scenario(test_client, scenario_key="c5_quality_gate_recovery")
    assert isinstance(res, ScenarioResult)
    assert res.passed is True
    assert any("quality_gate" in n.lower() for n in res.notes)


def _make_fake_face_landmarks(width: int = 320, height: int = 240) -> np.ndarray:
    pts = np.zeros((468, 3), dtype=np.float64)
    pts[1] = [width * 0.5, height * 0.5, 0.0]
    pts[152] = [width * 0.5, height * 0.8, 0.0]
    for loop, cx in ((LEFT_EYE_IDX, width * 0.4), (RIGHT_EYE_IDX, width * 0.6)):
        cy = height * 0.42
        pts[loop[0]] = [cx - 12.0, cy, 0.0]
        pts[loop[3]] = [cx + 12.0, cy, 0.0]
        pts[loop[1]] = [cx - 4.0, cy - 4.5, 0.0]
        pts[loop[5]] = [cx - 4.0, cy + 4.5, 0.0]
        pts[loop[2]] = [cx + 4.0, cy - 4.5, 0.0]
        pts[loop[4]] = [cx + 4.0, cy + 4.5, 0.0]
    mcx, mcy = width * 0.5, height * 0.68
    pts[MOUTH_OUTER_IDX[0]] = [mcx - 15.0, mcy, 0.0]
    pts[MOUTH_OUTER_IDX[4]] = [mcx + 15.0, mcy, 0.0]
    for upper_i, lower_i in zip((1, 2, 3), (7, 6, 5), strict=True):
        pts[MOUTH_OUTER_IDX[upper_i]] = [mcx, mcy - 0.25, 0.0]
        pts[MOUTH_OUTER_IDX[lower_i]] = [mcx, mcy + 0.25, 0.0]
    return pts


def test_scenario_rppg_disagreement_triggers_uncertain_with_real_rgb_frames(
    tmp_path: Path,
    config_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    """Enable C6 rPPG and exercise non-mock quality gate + real FaceAlertnessPipeline + POS."""
    custom_cfg_dir = tmp_path / "cfg"
    shutil.copytree(config_dir, custom_cfg_dir)
    thresh_path = custom_cfg_dir / "chiron_thresholds.yaml"
    cfg_data = yaml.safe_load(thresh_path.read_text(encoding="utf-8"))
    cfg_data["rppg"]["enabled"] = True
    cfg_data["rppg"]["cross_check_margin_bpm"] = 12.0
    thresh_path.write_text(yaml.safe_dump(cfg_data), encoding="utf-8")

    synthetic_imgs = generate_synthetic_face_rppg_sequence(
        target_hr_bpm=110.0,
        duration_sec=4.0,
        fps=20.0,
        noise_amplitude=0.002,
    )
    t0 = datetime.now(UTC)

    class _SyntheticHardwareCamera:
        """Simulates Pi/OpenCV camera WITHOUT pre-populated 'face_detected' metadata."""

        is_mock = False
        name = "SyntheticHardwareCamera"

        def __init__(self) -> None:
            self._idx = 0

        def open(self) -> None:
            return None

        def close(self) -> None:
            return None

        def health_check(self) -> bool:
            return True

        def set_defect(self, _defect: object) -> None:
            return None

        def get_defect(self) -> CameraDefect:
            return CameraDefect.NONE

        def read_frame(self) -> CameraFrame:
            img = synthetic_imgs[self._idx % len(synthetic_imgs)]
            ts = t0 + timedelta(seconds=self._idx * 0.05)  # 20 FPS
            self._idx += 1
            return CameraFrame(
                frame_rgb=img,
                width=img.shape[1],
                height=img.shape[0],
                timestamp_utc=ts,
                luma_mean=float(img.mean()),
                metadata={"backend": "synthetic_hardware"},
            )

    class _FakeFaceBackend:
        def detect(self, frame_rgb: np.ndarray) -> FaceLandmarkResult:
            h, w = frame_rgb.shape[:2]
            return FaceLandmarkResult(
                face_detected=True,
                confidence=0.95,
                landmarks_px=_make_fake_face_landmarks(w, h),
                yaw_deg=0.5,
                pitch_deg=1.0,
                roll_deg=0.0,
                chin_nose_ratio=0.98,
                face_center_px=(w * 0.5, h * 0.5),
            )

        def close(self) -> None:
            return None

    class _FakeHandBackend:
        def detect(self, _frame_rgb: np.ndarray) -> HandLandmarkResult:
            return HandLandmarkResult(hand_detected=False, confidence=0.0, landmarks_px=None)

        def close(self) -> None:
            return None

    def _real_face_pipeline(thresholds: ChironThresholdsConfig) -> FaceAlertnessPipeline:
        return FaceAlertnessPipeline(thresholds, backend=_FakeFaceBackend())

    def _real_hands_pipeline(thresholds: ChironThresholdsConfig) -> HandsTremorPipeline:
        return HandsTremorPipeline(thresholds, backend=_FakeHandBackend())

    monkeypatch.setattr("chiron.api.screening_runner.FaceAlertnessPipeline", _real_face_pipeline)
    monkeypatch.setattr("chiron.api.screening_runner.HandsTremorPipeline", _real_hands_pipeline)

    app = create_app(
        config_dir=custom_cfg_dir,
        db_path=tmp_path / "rppg_scenario.db",
        mode="mock",
    )
    with TestClient(app) as client:
        app.state.engine.camera = _SyntheticHardwareCamera()
        app.state.engine.face_backend = _FakeFaceBackend()
        res = execute_scenario(
            client,
            scenario_key="rppg_disagreement_uncertain",
            timeout_sec=10.0,
        )
        assert res.passed is True
        assert res.actual_readiness == "CAUTION"
        assert any("rppg" in r.lower() and "uncertain" in r.lower() for r in res.reasons)

        assessments = client.get("/api/v1/assessments").json()
        vitals_verdict = next(v for v in assessments[0]["verdicts"] if v["signal_name"] == "vitals")
        assert 102.0 <= vitals_verdict["metrics"]["rppg_hr_bpm"] <= 118.0


def test_run_all_scenarios_summary(test_client: TestClient):
    results = run_all_scenarios(test_client)
    assert len(results) >= 6
    assert all(r.passed for r in results)
