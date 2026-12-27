"""Hardware mode with nobody wearing the sensors must not invent a health result."""

import time

from fastapi.testclient import TestClient

from chiron.api.server import create_app
from chiron.core.schemas import SensorSample, SensorType


class _UnwornDriver:
    """Connected hardware that answers on I2C but has no person attached."""

    is_connected = True
    is_mock = False

    def __init__(self, stype, values, quality_ok):
        self.name = stype.value
        self._sample = SensorSample(sensor_type=stype, values=values, quality_ok=quality_ok)

    def connect(self): ...
    def disconnect(self): ...
    def waveform(self): return None
    def health_check(self): return True
    def read_sample(self): return self._sample


def test_unworn_hardware_reports_missing_signals_end_to_end(tmp_path, config_dir):
    app = create_app(
        config_dir=config_dir, db_path=tmp_path / "t.db", sensor_mode="hardware", camera_mode="mock"
    )
    with TestClient(app) as client:
        app.state.engine.sensors.drivers = {
            stype: _UnwornDriver(stype, values, ok)
            for stype, values, ok in (
                (SensorType.MAX30102, {"hr_bpm": 0.0, "spo2_pct": 0.0}, False),
                (SensorType.ADS1115_ECG, {"ecg_mv": 0.0, "ecg_hrv_ms": 0.0}, False),
                (SensorType.MAX30205, {"skin_temp_c": 20.15}, True),
                (SensorType.MPU6050, {k: 0.0 for k in ("gx_dps", "gy_dps", "gz_dps", "ax_g", "ay_g", "az_g")}, True),
            )
        }
        with client.websocket_connect("/ws/telemetry") as ws:
            frame = ws.receive_json()
        vitals = {k: v for k, v in frame["vitals"].items() if k != "timestamp_utc"}
        assert set(vitals.values()) == {None}
        assert frame["leads_status"] == "disconnected"

        sid = client.post(
            "/api/v1/session/start", json={"surgeon_id": "s-01", "time_scale": 0.005}
        ).json()["session_id"]
        client.post("/api/v1/session/consent", json={"session_id": sid, "accepted": True})
        deadline = time.monotonic() + 10.0
        current = {}
        while time.monotonic() < deadline and current.get("stage") not in ("RESULT", "ABORTED"):
            time.sleep(0.05)
            current = client.get("/api/v1/session/current").json()

    assert current["stage"] == "RESULT"
    status = {v["signal_name"]: v["status"] for v in current["result"]["verdicts"]}
    assert status["vitals"] == "MISSING"
    assert status["stress"] == "MISSING"
    assert current["result"]["readiness"] == "CAUTION"
