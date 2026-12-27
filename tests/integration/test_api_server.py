from pathlib import Path

from fastapi.testclient import TestClient

from chiron.api.server import create_app


def test_api_health_config_and_session_lifecycle(tmp_path: Path, config_dir: Path):
    app = create_app(config_dir=config_dir, db_path=tmp_path / "chiron_api.db", mode="mock")
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        root_body = root.json()
        assert root_body["service"] == "chiron-sidecar"
        assert root_body["status"] == "ok"
        assert root_body["health_endpoint"] == "/api/v1/health"
        assert "Chiron Pre-Op Screening" in root_body["message"]

        health = client.get("/api/v1/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["mode"] == "mock"
        assert body["pending_sync_count"] == 0

        cfg = client.get("/api/v1/config")
        assert cfg.status_code == 200
        assert cfg.json()["assessment"]["max_duration_sec"] == 90

        started = client.post("/api/v1/session/start", json={"surgeon_id": "surg-101"})
        assert started.status_code == 200
        session = started.json()
        assert session["stage"] == "CONSENT"
        assert session["consent_accepted"] is False

        rejected = client.post(
            "/api/v1/session/consent",
            json={"session_id": session["session_id"], "accepted": False},
        )
        assert rejected.status_code == 400

        accepted = client.post(
            "/api/v1/session/consent",
            json={"session_id": session["session_id"], "accepted": True},
        )
        assert accepted.status_code == 200
        assert accepted.json()["stage"] == "QUALITY_GATE"
        assert accepted.json()["consent_accepted"] is True

        aborted = client.post(
            "/api/v1/session/abort",
            json={"session_id": session["session_id"]},
        )
        assert aborted.status_code == 200
        assert aborted.json()["stage"] == "ABORTED"


def test_mock_profile_switch_reflected_on_websocket(tmp_path: Path, config_dir: Path):
    app = create_app(config_dir=config_dir, db_path=tmp_path / "chiron_ws.db", mode="mock")
    with TestClient(app) as client:
        res = client.post(
            "/api/v1/mock/profile",
            json={"profile": "unfit_vitals", "camera_defect": "dark"},
        )
        assert res.status_code == 200
        assert res.json()["profile"] == "unfit_vitals"

        with client.websocket_connect("/ws/telemetry") as ws:
            frame = ws.receive_json()
            assert frame["mock_profile"] == "unfit_vitals"
            assert frame["vitals"]["spo2_pct"] < 92.0
            assert frame["quality_gate"]["passed"] is False
            assert frame["camera_mode"] == "mock"
            assert frame["sensor_mode"] == "mock"


def test_camera_preview_mode_switching_and_cloud_status(tmp_path: Path, config_dir: Path):
    app = create_app(config_dir=config_dir, db_path=tmp_path / "chiron_modes.db", mode="mock")
    with TestClient(app) as client:
        health = client.get("/api/v1/health").json()
        assert health["camera_mode"] == "mock"
        assert health["sensor_mode"] == "mock"
        assert health["camera_ready"] is True
        assert health["cloud_status"] == "offline_mirror"
        models_dir = config_dir.parent / "models"
        assert health["fatigue_model_loaded"] is (models_dir / "fatigue_model.joblib").exists()
        assert health["stress_model_loaded"] is (models_dir / "stress_model.joblib").exists()

        preview = client.get("/api/v1/camera/frame.jpg?overlay=1&mirror=1")
        assert preview.status_code == 200
        assert preview.headers["content-type"] == "image/jpeg"
        assert preview.content[:3] == b"\xff\xd8\xff"

        with client.stream("GET", "/api/v1/camera/stream.mjpg?overlay=1&mirror=1") as stream_res:
            assert stream_res.status_code == 200
            assert "multipart/x-mixed-replace" in stream_res.headers["content-type"]
            first_chunk = next(stream_res.iter_bytes())
            assert len(first_chunk) > 0

        # Switching to unavailable OpenCV index must degrade gracefully without crashing server
        bad_cam = client.post(
            "/api/v1/mode",
            json={"camera_mode": "opencv", "camera_index": 15, "persist": False},
        )
        assert bad_cam.status_code == 200
        bad_body = bad_cam.json()
        assert bad_body["camera_mode"] == "opencv"
        assert bad_body["mode"] == "hybrid"
        assert bad_body["camera_ready"] is False
        assert bad_body["camera_error"]

        missing_preview = client.get("/api/v1/camera/frame.jpg")
        assert missing_preview.status_code == 503

        # Switch cleanly back to simulator
        restored = client.post(
            "/api/v1/mode",
            json={"camera_mode": "mock", "persist": False},
        )
        assert restored.status_code == 200
        assert restored.json()["camera_ready"] is True
        assert restored.json()["mode"] == "mock"

        cloud_status = client.get("/api/v1/cloud/status").json()
        assert cloud_status["status"] == "offline_mirror"
        assert cloud_status["cloud_enabled"] is False

        bad_cred = client.post(
            "/api/v1/cloud/connect",
            json={"credentials_path": str(tmp_path / "does_not_exist.json")},
        )
        assert bad_cred.status_code == 400


def test_create_app_nonblocking_cloud_and_live_runner_pacing(tmp_path, monkeypatch) -> None:
    """Verify nonblocking Firestore init and <= nominal live runner pacing."""
    import time
    from datetime import UTC, datetime
    from pathlib import Path

    import numpy as np
    from fastapi.testclient import TestClient

    from chiron.api.server import create_app
    from chiron.camera.face_metrics import (
        LEFT_EYE_IDX,
        MOUTH_OUTER_IDX,
        RIGHT_EYE_IDX,
        FaceLandmarkResult,
    )
    from chiron.camera.hands_tremor import HandLandmarkResult
    from chiron.camera.interfaces import CameraFrame
    from chiron.cloud.firebase_client import FirebaseClient

    pull_called_during_init = []

    def _spy_pull(self, limit: int = 50):
        pull_called_during_init.append(limit)
        return {"assessments": 0, "alerts": 0, "roster": 0}

    monkeypatch.setattr(FirebaseClient, "pull_from_cloud", _spy_pull)

    cfg_dir = Path(__file__).resolve().parents[2] / "config"
    app = create_app(
        config_dir=cfg_dir,
        db_path=tmp_path / "fast_boot.db",
        mode="mock",
        camera_mode="mock",
        sensor_mode="mock",
    )
    assert pull_called_during_init == []

    class _FakeFace:
        def detect(self, frame_rgb):
            pts = np.zeros((468, 3), dtype=np.float64)
            pts[list(LEFT_EYE_IDX)] = np.array(
                [
                    [100, 100, 0],
                    [105, 96, 0],
                    [115, 96, 0],
                    [120, 100, 0],
                    [115, 104, 0],
                    [105, 104, 0],
                ],
                dtype=np.float64,
            )
            pts[list(RIGHT_EYE_IDX)] = np.array(
                [
                    [160, 100, 0],
                    [165, 96, 0],
                    [175, 96, 0],
                    [180, 100, 0],
                    [175, 104, 0],
                    [165, 104, 0],
                ],
                dtype=np.float64,
            )
            pts[list(MOUTH_OUTER_IDX)] = np.array(
                [
                    [125, 150, 0],
                    [135, 148, 0],
                    [145, 148, 0],
                    [155, 150, 0],
                    [145, 152, 0],
                    [135, 152, 0],
                    [130, 150, 0],
                    [150, 150, 0],
                ],
                dtype=np.float64,
            )
            return FaceLandmarkResult(
                face_detected=True,
                confidence=0.95,
                landmarks_px=pts,
                yaw_deg=1.0,
                pitch_deg=-1.0,
                roll_deg=0.5,
                chin_nose_ratio=0.98,
                face_center_px=(160.0, 120.0),
            )

        def close(self):
            pass

    class _FakeHand:
        def detect(self, _frame_rgb):
            pts = np.zeros((21, 3), dtype=np.float64)
            pts[8] = [140.0, 120.0, 0.0]
            return HandLandmarkResult(hand_detected=True, confidence=0.94, landmarks_px=pts)

        def close(self):
            pass

    class _LiveCamStub:
        is_mock = False
        name = "FakeOpenCV"

        def open(self):
            pass

        def close(self):
            pass

        def health_check(self):
            return True

        def set_defect(self, _d):
            pass

        def read_frame(self):
            img = np.full((240, 320, 3), 130, dtype=np.uint8)
            return CameraFrame(
                frame_rgb=img,
                width=320,
                height=240,
                timestamp_utc=datetime.now(UTC),
                luma_mean=130.0,
                metadata={"backend": "stub"},
            )

    with TestClient(app) as client:
        st = app.state.engine
        st.camera = _LiveCamStub()
        st.face_backend = _FakeFace()
        st.hand_backend = _FakeHand()

        s = client.post(
            "/api/v1/session/start", json={"surgeon_id": "surgeon-demo-01", "time_scale": 0.04}
        ).json()
        client.post(
            "/api/v1/session/consent", json={"session_id": s["session_id"], "accepted": True}
        )

        saw_hand = False
        saw_ear = False
        final = None
        t0 = time.perf_counter()
        while time.perf_counter() - t0 < 8.0:
            cur = client.get("/api/v1/session/current").json()
            if st.latest_hand_detected is True:
                saw_hand = True
            if st.latest_ear is not None:
                saw_ear = True
            if cur and cur["stage"] == "RESULT":
                final = cur
                break
            time.sleep(0.05)

        assert final is not None
        assert final["elapsed_sec"] == 80.0
        assert saw_hand is True
        assert saw_ear is True


def test_api_sync_flush_force_and_telemetry_nan_resilience(tmp_path: Path, config_dir: Path):
    app = create_app(config_dir=config_dir, db_path=tmp_path / "chiron_flush.db", mode="mock")
    with TestClient(app) as client:
        # Enqueue an assessment directly
        from chiron.core.schemas import AssessmentResult, ReadinessState

        res = AssessmentResult(
            session_id="sess-flush-test",
            surgeon_id="surgeon-demo-01",
            readiness=ReadinessState.FIT,
            composite_score=0.1,
            reasons=[],
        )
        app.state.engine.sync_queue.enqueue_assessment(res)
        assert app.state.engine.sync_queue.count_pending() == 1

        # Manual flush endpoint with force=True
        flush_resp = client.post("/api/v1/sync/flush?force=true")
        assert flush_resp.status_code == 200
        body = flush_resp.json()
        assert "flushed" in body
        assert "pending_sync_count" in body

        # Simulate NaN rppg value and verify websocket frame sanitizes it to None
        app.state.engine.latest_rppg_hr_bpm = float("nan")
        with client.websocket_connect("/ws/telemetry") as ws:
            frame = ws.receive_json()
            assert frame["rppg_hr_bpm"] is None
            assert isinstance(frame["vitals"], dict)

        # Model analytics and figure retrieval endpoint test
        analytics_resp = client.get("/api/v1/models/analytics")
        assert analytics_resp.status_code == 200
        adata = analytics_resp.json()
        assert "fatigue_model" in adata
        assert "stress_model" in adata
        assert adata["fatigue_model"]["metrics"]["accuracy"] >= 0.84
        assert adata["stress_model"]["metrics"]["accuracy"] >= 0.86
        assert len(adata["figures"]) >= 10
        # Verify 5 multimodal sensor modalities including EDA
        stress_modalities = [m["modality"] for m in adata["stress_model"]["modalities"]]
        assert any("EDA" in m or "Electrodermal" in m for m in stress_modalities)

        # Test multiple clinical figures retrieval
        for fig_name in (
            "fatigue_confusion_matrix.png",
            "stress_confusion_matrix_3class.png",
            "stress_modality_contributions.png",
            "fatigue_roc_pr_curves.png",
        ):
            fig_resp = client.get(f"/api/v1/models/figures/{fig_name}")
            assert fig_resp.status_code == 200
            assert fig_resp.headers["content-type"] == "image/png"
            assert len(fig_resp.content) > 1000


def test_preview_jpeg_renders_hand_hud_during_tremor_stage(tmp_path: Path, config_dir: Path):
    from datetime import UTC, datetime

    import numpy as np
    from fastapi.testclient import TestClient

    from chiron.api.server import _render_preview_jpeg, create_app
    from chiron.camera.hands_tremor import HandLandmarkResult
    from chiron.camera.interfaces import CameraFrame
    from chiron.core.schemas import AssessmentSession, AssessmentStage

    app = create_app(config_dir=config_dir, db_path=tmp_path / "hud_test.db", mode="mock")
    with TestClient(app) as client:
        st = app.state.engine
        st.active_session = AssessmentSession(
            session_id="sess-hud-01",
            surgeon_id="surgeon-demo-01",
            stage=AssessmentStage.TREMOR,
            consent_accepted=True,
        )
        # With hand detected
        pts = np.zeros((21, 3), dtype=np.float64)
        pts[0] = [320.0, 300.0, 0.0]
        pts[9] = [320.0, 200.0, 0.0]
        for idx, off in ((4, -40), (8, -20), (12, 0), (16, 20), (20, 40)):
            pts[idx] = [320.0 + off, 140.0, 0.0]
        st.latest_hand = HandLandmarkResult(hand_detected=True, confidence=0.92, landmarks_px=pts)

        frame = CameraFrame(
            frame_rgb=np.full((480, 640, 3), 120, dtype=np.uint8),
            width=640,
            height=480,
            timestamp_utc=datetime.now(UTC),
            luma_mean=120.0,
        )
        jpeg_bytes = _render_preview_jpeg(st, frame, overlay=True, mirror=True)
        assert jpeg_bytes is not None
        assert len(jpeg_bytes) > 1000

        # Also test without hand detected during TREMOR
        st.latest_hand = HandLandmarkResult(hand_detected=False, confidence=0.0)
        jpeg_no_hand = _render_preview_jpeg(st, frame, overlay=True, mirror=True)
        assert jpeg_no_hand is not None
        assert len(jpeg_no_hand) > 1000


def test_camera_frame_and_stream_endpoints(tmp_path: Path, config_dir: Path):
    app = create_app(config_dir=config_dir, db_path=tmp_path / "stream_test.db", mode="mock")
    with TestClient(app) as client:
        # 1. frame.jpg returns 200 and image/jpeg
        resp = client.get("/api/v1/camera/frame.jpg")
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "image/jpeg"
        assert len(resp.content) > 500

        # 2. stream.mjpg returns multipart/x-mixed-replace and can stream chunks
        with client.stream("GET", "/api/v1/camera/stream.mjpg") as stream_resp:
            assert stream_resp.status_code == 200
            assert "multipart/x-mixed-replace" in stream_resp.headers["content-type"]
            first_chunk = next(stream_resp.iter_bytes())
            assert b"--frame" in first_chunk or len(first_chunk) > 0

