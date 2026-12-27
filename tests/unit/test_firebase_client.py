"""TDD unit tests for Chiron cloud Firestore + offline SQLite mirror client."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from chiron.cloud.firebase_client import FirebaseClient
from chiron.core.schemas import (
    AlertRecord,
    AssessmentResult,
    ReadinessState,
    RosterEntry,
    SurgeonProfile,
)
from chiron.core.sync_queue import OfflineSyncQueue


class _FakeDocumentRef:
    def __init__(self, store: dict[str, dict[str, Any]], doc_id: str) -> None:
        self._store = store
        self._doc_id = doc_id

    def set(self, data: dict[str, Any], merge: bool = False) -> None:
        if merge and self._doc_id in self._store:
            merged = dict(self._store[self._doc_id])
            merged.update(data)
            self._store[self._doc_id] = merged
        else:
            self._store[self._doc_id] = dict(data)

    def update(self, data: dict[str, Any]) -> None:
        if self._doc_id not in self._store:
            raise KeyError(self._doc_id)
        self._store[self._doc_id].update(data)

    def delete(self) -> None:
        self._store.pop(self._doc_id, None)


class _FakeCollectionRef:
    def __init__(self, store: dict[str, dict[str, Any]]) -> None:
        self._store = store

    def document(self, doc_id: str) -> _FakeDocumentRef:
        return _FakeDocumentRef(self._store, doc_id)


class _FakeFirestoreDB:
    def __init__(self) -> None:
        self.collections: dict[str, dict[str, dict[str, Any]]] = {}

    def collection(self, name: str) -> _FakeCollectionRef:
        store = self.collections.setdefault(name, {})
        return _FakeCollectionRef(store)


def test_offline_mirror_persists_assessments_roster_alerts_and_calibration(tmp_path: Path):
    client = FirebaseClient(db_path=tmp_path / "local.db")
    assert client.cloud_enabled is False

    now = datetime.now(UTC)
    roster_item = RosterEntry(
        roster_id="r-101",
        surgeon_id="surg-02",
        display_name="Dr. Nadia",
        specialty="neuro",
        shift_start_utc=now - timedelta(hours=1),
        shift_end_utc=now + timedelta(hours=7),
        available=True,
    )
    client.upsert_roster_entry(roster_item)
    roster = client.list_roster()
    assert len(roster) == 1
    assert roster[0].surgeon_id == "surg-02"

    client.upsert_surgeon(
        SurgeonProfile(
            surgeon_id="surg-02",
            display_name="Dr. Nadia",
            specialty="neuro",
            role="surgeon",
            email="nadia@hospital.org",
        )
    )
    assert len(client.list_surgeons()) == 1

    res = AssessmentResult(
        session_id="sess-cloud-01",
        surgeon_id="surg-01",
        readiness=ReadinessState.UNFIT,
        composite_score=0.91,
        reasons=["Critical SpO2 89.0% < 92.0%"],
        replacement_surgeon_id="surg-02",
        replacement_surgeon_name="Dr. Nadia",
    )
    synced = client.save_assessment(res)
    assert synced is False  # offline mirror only
    assert [a.session_id for a in client.list_assessments()] == ["sess-cloud-01"]

    alert = AlertRecord(
        alert_id="alert-01",
        session_id="sess-cloud-01",
        surgeon_id="surg-01",
        readiness=ReadinessState.UNFIT,
        reasons=res.reasons,
        replacement_surgeon_id="surg-02",
        replacement_surgeon_name="Dr. Nadia",
    )
    client.create_alert(alert)
    assert client.acknowledge_alert("alert-01", acknowledged_by="sup-01") is True
    alerts = client.list_alerts()
    assert len(alerts) == 1
    assert alerts[0].acknowledged is True
    assert alerts[0].acknowledged_by == "sup-01"

    client.delete_roster_entry("r-101")
    assert client.list_roster() == []


def test_cloud_sync_and_queue_flush_writes_firestore_collections(tmp_path: Path):
    fake_db = _FakeFirestoreDB()
    client = FirebaseClient(db_path=tmp_path / "local.db", firestore_db=fake_db)
    assert client.cloud_enabled is True

    queue = OfflineSyncQueue(tmp_path / "local.db")
    queued_res = AssessmentResult(
        session_id="sess-queued-01",
        surgeon_id="surg-05",
        readiness=ReadinessState.FIT,
        composite_score=0.05,
        reasons=["All signals nominal"],
    )
    queue.enqueue_assessment(queued_res)
    assert queue.count_pending() == 1

    flushed = client.flush_sync_queue(queue)
    assert flushed == 1
    assert queue.count_pending() == 0
    assert "sess-queued-01" in fake_db.collections["assessments"]

    client.save_calibration(
        calibration_id="cal-01",
        payload={"device_id": "chiron-pi-01", "offsets": {"hr_bpm_offset": -1.2}},
    )
    assert "cal-01" in fake_db.collections["calibrations"]

    # Test flush_sync_queue retry tracking on failing remote write
    failing_client = FirebaseClient(db_path=tmp_path / "local.db", firestore_db=fake_db)
    # Monkey-patch save_assessment to simulate a network write failure
    failing_client.save_assessment = lambda res: False  # type: ignore[method-assign]
    fail_res = AssessmentResult(
        session_id="sess-fail-retry",
        surgeon_id="surg-05",
        readiness=ReadinessState.FIT,
        composite_score=0.05,
        reasons=["All signals nominal"],
    )
    queue.enqueue_assessment(fail_res)
    assert queue.count_pending() == 1
    flushed_fail = failing_client.flush_sync_queue(queue)
    assert flushed_fail == 0
    assert queue.count_pending() == 1
    # Check that retry attempt was recorded
    assert len(queue.list_eligible_pending(backoff_base_sec=10.0)) == 0

    # With force=True, manual flush overrides backoff
    assert len(queue.list_eligible_pending(ignore_backoff=True)) == 1


def test_remote_set_failure_tracks_last_error(tmp_path: Path):
    class _ErrorDocRef:
        def set(self, data: dict[str, Any], merge: bool = False) -> None:
            raise RuntimeError("Simulated Firestore IAM error")

    class _ErrorDB:
        def collection(self, name: str):
            return type("Col", (), {"document": lambda self, doc_id: _ErrorDocRef()})()

    error_db = _ErrorDB()
    client = FirebaseClient(db_path=tmp_path / "err.db", firestore_db=error_db)
    res = AssessmentResult(
        session_id="sess-err-01",
        surgeon_id="surg-01",
        readiness=ReadinessState.FIT,
        composite_score=0.1,
        reasons=[],
    )
    saved = client.save_assessment(res)
    assert saved is False
    assert client.last_error is not None
    assert "Simulated Firestore IAM error" in client.last_error
    diag = client.diagnostic_status()
    assert diag["last_error"] == client.last_error
