"""End-to-end integration tests for Chiron <= 90s screening protocol & dashboard API."""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from chiron.api.server import create_app
from chiron.ml.stress_inference import StressClassifier
from chiron.ml.stress_pipeline import extract_stress_window_features


def _run_accelerated_session(
    client: TestClient,
    *,
    surgeon_id: str,
    profile: str,
    defect: str = "none",
    timeout_sec: float = 5.0,
) -> dict:
    sw = client.post(
        "/api/v1/mock/profile",
        json={"profile": profile, "camera_defect": defect},
    )
    assert sw.status_code == 200

    started = client.post(
        "/api/v1/session/start",
        json={"surgeon_id": surgeon_id, "time_scale": 0.005},
    )
    assert started.status_code == 200
    session_id = started.json()["session_id"]

    consented = client.post(
        "/api/v1/session/consent",
        json={"session_id": session_id, "accepted": True},
    )
    assert consented.status_code == 200

    deadline = time.monotonic() + timeout_sec
    while time.monotonic() < deadline:
        cur = client.get("/api/v1/session/current")
        assert cur.status_code == 200
        payload = cur.json()
        if payload and payload["stage"] == "RESULT" and payload["result"] is not None:
            return payload
        time.sleep(0.05)
    raise AssertionError(f"Screening flow for {profile} did not reach RESULT within {timeout_sec}s")


def test_full_screening_scenarios_change_readiness_alerts_and_replacement(
    tmp_path: Path,
    config_dir: Path,
):
    app = create_app(
        config_dir=config_dir,
        db_path=tmp_path / "chiron_flow.db",
        mode="mock",
    )
    with TestClient(app) as client:
        # 1) FIT scenario
        fit_session = _run_accelerated_session(
            client,
            surgeon_id="surgeon-demo-01",
            profile="fit",
        )
        assert fit_session["result"]["readiness"] == "FIT"
        assert fit_session["result"]["replacement_surgeon_id"] is None
        assert len(fit_session["result"]["verdicts"]) == 4

        # 2) CAUTION_FATIGUE scenario -> rest countdown recommended
        caution_session = _run_accelerated_session(
            client,
            surgeon_id="surgeon-demo-01",
            profile="caution_fatigue",
        )
        assert caution_session["result"]["readiness"] == "CAUTION"
        assert caution_session["result"]["retest_recommended_sec"] == 900

        # 3) UNFIT_TREMOR scenario -> alert created + specialty replacement assigned
        unfit_session = _run_accelerated_session(
            client,
            surgeon_id="surgeon-demo-01",
            profile="unfit_tremor",
        )
        assert unfit_session["result"]["readiness"] == "UNFIT"
        assert unfit_session["result"]["replacement_surgeon_id"] == "surg-cardiac-02"

        # 4) UNCERTAIN scenario -> flagged, never FIT
        uncertain_session = _run_accelerated_session(
            client,
            surgeon_id="surgeon-demo-01",
            profile="uncertain",
        )
        assert uncertain_session["result"]["readiness"] != "FIT"
        joined = " ".join(uncertain_session["result"]["reasons"]).lower()
        assert "uncertain" in joined

        # Dashboard history, roster, and alert acknowledgement endpoints
        assessments = client.get("/api/v1/assessments").json()
        assert len(assessments) == 4

        alerts = client.get("/api/v1/alerts").json()
        assert len(alerts) == 1
        alert_id = alerts[0]["alert_id"]
        ack = client.post(
            f"/api/v1/alerts/{alert_id}/acknowledge",
            json={"acknowledged_by": "sup-admin-01"},
        )
        assert ack.status_code == 200
        assert ack.json()["acknowledged"] is True

        # Roster CRUD
        now = datetime.now(UTC)
        new_roster = {
            "roster_id": "roster-temp-99",
            "surgeon_id": "surg-ortho-99",
            "display_name": "Dr. Samir",
            "specialty": "ortho",
            "shift_start_utc": (now - timedelta(hours=1)).isoformat(),
            "shift_end_utc": (now + timedelta(hours=5)).isoformat(),
            "available": True,
        }
        up = client.post("/api/v1/roster", json=new_roster)
        assert up.status_code == 200
        roster = client.get("/api/v1/roster").json()
        assert any(r["roster_id"] == "roster-temp-99" for r in roster)

        deleted = client.delete("/api/v1/roster/roster-temp-99")
        assert deleted.status_code == 200
        assert deleted.json()["deleted"] is True


def test_c5_quality_gate_blocks_until_defect_cleared(tmp_path: Path, config_dir: Path):
    app = create_app(
        config_dir=config_dir,
        db_path=tmp_path / "chiron_qg.db",
        mode="mock",
    )
    with TestClient(app) as client:
        client.post(
            "/api/v1/mock/profile",
            json={"profile": "fit", "camera_defect": "dark"},
        )
        started = client.post(
            "/api/v1/session/start",
            json={"surgeon_id": "surgeon-demo-01", "time_scale": 0.005},
        ).json()
        client.post(
            "/api/v1/session/consent",
            json={"session_id": started["session_id"], "accepted": True},
        )
        time.sleep(0.25)
        blocked = client.get("/api/v1/session/current").json()
        assert blocked["stage"] == "QUALITY_GATE"

        # Clear defect -> flow completes automatically
        client.post(
            "/api/v1/mock/profile",
            json={"profile": "fit", "camera_defect": "none"},
        )
        deadline = time.monotonic() + 5.0
        completed = None
        while time.monotonic() < deadline:
            cur = client.get("/api/v1/session/current").json()
            if cur and cur["stage"] == "RESULT":
                completed = cur
                break
            time.sleep(0.05)
        assert completed is not None
        assert completed["result"]["readiness"] == "FIT"


def test_mock_screening_emits_wesad_compatible_wrist_temp_and_nondegenerate_bvp_hrv(
    tmp_path: Path,
    config_dir: Path,
    monkeypatch,
):
    captured: dict = {}
    orig_predict = StressClassifier.predict_from_windows

    def _spy_predict(self, **kwargs):
        captured.update(kwargs)
        return orig_predict(self, **kwargs)

    monkeypatch.setattr(StressClassifier, "predict_from_windows", _spy_predict)

    app = create_app(
        config_dir=config_dir,
        db_path=tmp_path / "chiron_mock_wrist.db",
        mode="mock",
    )
    with TestClient(app) as client:
        fit_session = _run_accelerated_session(
            client,
            surgeon_id="surgeon-demo-01",
            profile="fit",
        )
        assert fit_session["result"]["readiness"] == "FIT"

    assert captured
    temp_mean = float(np.mean(captured["temp_c"]))
    assert 32.0 <= temp_mean <= 35.0
    feature_inputs = {k: v for k, v in captured.items() if k != "thresholds"}
    feats = extract_stress_window_features(**feature_inputs)
    assert feats[1] > 5.0  # non-zero HRV SDNN (ms)
    assert feats[11] > 0.001  # non-zero wrist micro-motion std (g)


def test_screening_session_handles_transient_sensor_disconnection_gracefully(
    tmp_path: Path,
    config_dir: Path,
):
    from chiron.core.schemas import SensorType

    app = create_app(
        config_dir=config_dir,
        db_path=tmp_path / "chiron_sensor_fail.db",
        mode="mock",
    )
    with TestClient(app) as client:
        started = client.post(
            "/api/v1/session/start",
            json={"surgeon_id": "surgeon-demo-01", "time_scale": 0.005},
        ).json()
        session_id = started["session_id"]

        # Force a driver read failure during screening
        st = app.state.engine
        bad_driver = st.sensors.drivers[SensorType.MAX30205]

        def _failing_read():
            raise RuntimeError("Simulated I2C bus error on MAX30205")

        bad_driver.read_sample = _failing_read

        client.post(
            "/api/v1/session/consent",
            json={"session_id": session_id, "accepted": True},
        )

        deadline = time.monotonic() + 5.0
        completed = None
        while time.monotonic() < deadline:
            cur = client.get("/api/v1/session/current").json()
            if cur and cur["stage"] in ("RESULT", "ABORTED"):
                completed = cur
                break
            time.sleep(0.05)

        assert completed is not None
        assert completed["stage"] == "RESULT"
        assert completed["result"] is not None
