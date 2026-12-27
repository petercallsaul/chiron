"""Offline-first Firestore client + SQLite local store for Chiron collections."""

from __future__ import annotations

import json
import logging
import os
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from chiron.core.schemas import AlertRecord, AssessmentResult, RosterEntry, SurgeonProfile, utc_now
from chiron.core.sync_queue import OfflineSyncQueue

LOGGER = logging.getLogger(__name__)


def _try_connect_firestore(
    project_id: str | None = None,
    *,
    reinitialize: bool = False,
) -> tuple[Any | None, str | None]:
    """Connect to Firebase Admin Firestore only when explicit credentials or emulator exist."""
    cred_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
    emulator_host = os.getenv("FIRESTORE_EMULATOR_HOST", "").strip()
    resolved_project = (project_id or os.getenv("FIREBASE_PROJECT_ID", "")).strip()

    if not emulator_host:
        if not cred_path:
            return None, "GOOGLE_APPLICATION_CREDENTIALS is not configured."
        if not Path(cred_path).exists():
            return None, f"Service account JSON not found at '{cred_path}'."

    try:
        import firebase_admin
        from firebase_admin import credentials, firestore

        if reinitialize and firebase_admin._apps:
            for existing_app in list(firebase_admin._apps.values()):
                firebase_admin.delete_app(existing_app)

        if not firebase_admin._apps:
            options = {"projectId": resolved_project} if resolved_project else None
            if cred_path and Path(cred_path).exists():
                cred = credentials.Certificate(cred_path)
                firebase_admin.initialize_app(cred, options=options)
            else:
                firebase_admin.initialize_app(options=options)
        return firestore.client(), None
    except Exception as exc:  # pragma: no cover - optional runtime cloud connector
        LOGGER.warning("Firebase Admin unavailable (%s); staying on offline local mirror.", exc)
        return None, str(exc)


class FirebaseClient:
    """Synchronizes assessments, alerts, roster, surgeons, and calibrations.

    All writes are persisted locally in SQLite so Windows desktop & Raspberry Pi 4
    kiosks keep working offline and drain cleanly into Cloud Firestore once enabled.
    """

    def __init__(
        self,
        db_path: Path | str,
        *,
        firestore_db: Any | None = None,
        project_id: str | None = None,
        auto_connect: bool = True,
    ) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._injected_firestore = firestore_db is not None
        self._project_id_override = project_id
        self._last_error: str | None = None
        self._init_schema()
        if firestore_db is not None:
            self._firestore_db = firestore_db
        elif auto_connect:
            self._firestore_db, self._last_error = _try_connect_firestore(project_id=project_id)
        else:
            self._firestore_db = None

    @property
    def cloud_enabled(self) -> bool:
        """Return True when a Firestore client (live or injected/emulator) is active."""
        return self._firestore_db is not None

    @property
    def last_error(self) -> str | None:
        return self._last_error

    def diagnostic_status(self) -> dict[str, Any]:
        """Return non-secret Cloud Firestore connection diagnostics."""
        cred_path = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "").strip()
        emulator_host = os.getenv("FIRESTORE_EMULATOR_HOST", "").strip()
        project_id = (
            self._project_id_override or os.getenv("FIREBASE_PROJECT_ID", "")
        ).strip()
        if not project_id and cred_path and Path(cred_path).is_file():
            try:
                parsed = json.loads(Path(cred_path).read_text(encoding="utf-8"))
                project_id = str(parsed.get("project_id", "")).strip()
            except Exception:
                pass
        return {
            "cloud_enabled": self.cloud_enabled,
            "project_id": project_id or None,
            "credentials_configured": bool(cred_path),
            "credentials_path_exists": bool(cred_path and Path(cred_path).exists()),
            "emulator_active": bool(emulator_host),
            "last_error": self._last_error,
        }

    def reconnect(self, project_id: str | None = None, *, reinitialize: bool = True) -> bool:
        """Reconnect Firebase Admin Firestore client after credentials or env changes."""
        if self._injected_firestore:
            return self.cloud_enabled
        if project_id is not None:
            self._project_id_override = project_id
        self._firestore_db, self._last_error = _try_connect_firestore(
            project_id=self._project_id_override,
            reinitialize=reinitialize,
        )
        return self.cloud_enabled

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self._db_path, timeout=30.0, check_same_thread=False)
        conn.execute("PRAGMA busy_timeout = 30000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS assessments_store (
                    session_id TEXT PRIMARY KEY,
                    surgeon_id TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS alerts_store (
                    alert_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    acknowledged INTEGER NOT NULL DEFAULT 0,
                    payload_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS on_call_roster_store (
                    roster_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    shift_start_utc TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS surgeons_store (
                    surgeon_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS calibrations_store (
                    calibration_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def _remote_set(self, collection_name: str, doc_id: str, payload: dict[str, Any]) -> bool:
        if self._firestore_db is None:
            return False
        try:
            self._firestore_db.collection(collection_name).document(doc_id).set(payload)
            self._last_error = None
            return True
        except Exception as exc:  # pragma: no cover - network/IAM runtime fault guard
            LOGGER.warning("Firestore set(%s/%s) failed: %s", collection_name, doc_id, exc)
            self._last_error = f"Firestore {collection_name}/{doc_id} set failed: {exc}"
            return False

    def save_assessment(self, result: AssessmentResult) -> bool:
        """Persist AssessmentResult to local mirror and, when active, Firestore."""
        payload = result.model_dump(mode="json")
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO assessments_store
                        (session_id, surgeon_id, payload_json, created_at_utc)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        result.session_id,
                        result.surgeon_id,
                        result.model_dump_json(),
                        result.created_at_utc.isoformat(),
                    ),
                )
                conn.commit()
        except Exception as exc:
            LOGGER.error("Local SQLite save_assessment failed for %s: %s", result.session_id, exc)
            self._last_error = f"Local storage error: {exc}"
            return False
        return self._remote_set("assessments", result.session_id, payload)

    def list_assessments(self, limit: int = 50) -> list[AssessmentResult]:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM assessments_store
                    ORDER BY created_at_utc DESC
                    LIMIT ?
                    """,
                    (max(1, limit),),
                ).fetchall()
            return [AssessmentResult.model_validate_json(r[0]) for r in rows]
        except Exception as exc:
            LOGGER.error("Local SQLite list_assessments failed: %s", exc)
            return []

    def create_alert(self, alert: AlertRecord) -> bool:
        """Store supervisor AlertRecord locally and create Firestore document."""
        payload = alert.model_dump(mode="json")
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO alerts_store
                        (alert_id, session_id, acknowledged, payload_json, created_at_utc)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (
                        alert.alert_id,
                        alert.session_id,
                        1 if alert.acknowledged else 0,
                        alert.model_dump_json(),
                        alert.created_at_utc.isoformat(),
                    ),
                )
                conn.commit()
        except Exception as exc:
            LOGGER.error("Local SQLite create_alert failed for %s: %s", alert.alert_id, exc)
            self._last_error = f"Local alert storage error: {exc}"
            return False
        return self._remote_set("alerts", alert.alert_id, payload)

    def acknowledge_alert(self, alert_id: str, *, acknowledged_by: str) -> bool:
        """Mark an existing alert acknowledged locally and in Firestore."""
        record: AlertRecord | None = None
        try:
            with self._connect() as conn:
                row = conn.execute(
                    "SELECT payload_json FROM alerts_store WHERE alert_id = ?",
                    (alert_id,),
                ).fetchone()
                if row is None:
                    return False
                record = AlertRecord.model_validate_json(row[0])
                record.acknowledged = True
                record.acknowledged_by = acknowledged_by
                record.acknowledged_at_utc = utc_now()
                conn.execute(
                    """
                    UPDATE alerts_store
                    SET acknowledged = 1, payload_json = ?
                    WHERE alert_id = ?
                    """,
                    (record.model_dump_json(), alert_id),
                )
                conn.commit()
        except Exception as exc:
            LOGGER.error("Local SQLite acknowledge_alert failed for %s: %s", alert_id, exc)
            self._last_error = f"Local acknowledge_alert error: {exc}"
            return False

        if self._firestore_db is not None and record is not None:
            try:
                self._firestore_db.collection("alerts").document(alert_id).update(
                    {
                        "acknowledged": True,
                        "acknowledged_by": acknowledged_by,
                        "acknowledged_at_utc": record.acknowledged_at_utc.isoformat()
                        if record.acknowledged_at_utc
                        else None,
                    }
                )
            except Exception as exc:  # pragma: no cover
                LOGGER.warning("Firestore acknowledge_alert(%s) failed: %s", alert_id, exc)
                self._last_error = f"Firestore acknowledge_alert failed: {exc}"
        return True

    def list_alerts(self, limit: int = 50) -> list[AlertRecord]:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM alerts_store
                    ORDER BY created_at_utc DESC
                    LIMIT ?
                    """,
                    (max(1, limit),),
                ).fetchall()
            return [AlertRecord.model_validate_json(r[0]) for r in rows]
        except Exception as exc:
            LOGGER.error("Local SQLite list_alerts failed: %s", exc)
            return []

    def upsert_roster_entry(self, entry: RosterEntry) -> bool:
        """Create or update an on-call roster entry."""
        payload = entry.model_dump(mode="json")
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO on_call_roster_store
                        (roster_id, payload_json, shift_start_utc)
                    VALUES (?, ?, ?)
                    """,
                    (entry.roster_id, entry.model_dump_json(), entry.shift_start_utc.isoformat()),
                )
                conn.commit()
        except Exception as exc:
            LOGGER.error("Local SQLite upsert_roster_entry failed for %s: %s", entry.roster_id, exc)
            self._last_error = f"Local roster error: {exc}"
            return False
        return self._remote_set("on_call_roster", entry.roster_id, payload)

    def delete_roster_entry(self, roster_id: str) -> bool:
        deleted = False
        try:
            with self._connect() as conn:
                cur = conn.execute(
                    "DELETE FROM on_call_roster_store WHERE roster_id = ?",
                    (roster_id,),
                )
                conn.commit()
                deleted = cur.rowcount > 0
        except Exception as exc:
            LOGGER.error("Local SQLite delete_roster_entry failed for %s: %s", roster_id, exc)
            self._last_error = f"Local delete roster error: {exc}"
            return False

        if self._firestore_db is not None:
            try:
                self._firestore_db.collection("on_call_roster").document(roster_id).delete()
            except Exception as exc:  # pragma: no cover
                LOGGER.warning("Firestore delete_roster_entry(%s) failed: %s", roster_id, exc)
                self._last_error = f"Firestore delete_roster_entry failed: {exc}"
        return deleted

    def list_roster(self) -> list[RosterEntry]:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    """
                    SELECT payload_json FROM on_call_roster_store
                    ORDER BY shift_start_utc DESC
                    """
                ).fetchall()
            return [RosterEntry.model_validate_json(r[0]) for r in rows]
        except Exception as exc:
            LOGGER.error("Local SQLite list_roster failed: %s", exc)
            return []

    def upsert_surgeon(self, profile: SurgeonProfile) -> bool:
        payload = profile.model_dump(mode="json")
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO surgeons_store (surgeon_id, payload_json)
                    VALUES (?, ?)
                    """,
                    (profile.surgeon_id, profile.model_dump_json()),
                )
                conn.commit()
        except Exception as exc:
            LOGGER.error("Local SQLite upsert_surgeon failed for %s: %s", profile.surgeon_id, exc)
            self._last_error = f"Local surgeon error: {exc}"
            return False
        return self._remote_set("surgeons", profile.surgeon_id, payload)

    def list_surgeons(self) -> list[SurgeonProfile]:
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT payload_json FROM surgeons_store ORDER BY surgeon_id ASC"
                ).fetchall()
            return [SurgeonProfile.model_validate_json(r[0]) for r in rows]
        except Exception as exc:
            LOGGER.error("Local SQLite list_surgeons failed: %s", exc)
            return []

    def save_calibration(self, calibration_id: str, payload: dict[str, Any]) -> bool:
        now_iso = utc_now().isoformat()
        try:
            with self._connect() as conn:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO calibrations_store
                        (calibration_id, payload_json, created_at_utc)
                    VALUES (?, ?, ?)
                    """,
                    (calibration_id, json.dumps(payload), now_iso),
                )
                conn.commit()
        except Exception as exc:
            LOGGER.error("Local SQLite save_calibration failed for %s: %s", calibration_id, exc)
            self._last_error = f"Local calibration error: {exc}"
            return False
        return self._remote_set("calibrations", calibration_id, payload)

    def flush_sync_queue(self, sync_queue: OfflineSyncQueue, *, force: bool = False) -> int:
        """Push pending local assessments to active Firestore; returns count synced."""
        if self._firestore_db is None:
            return 0
        flushed = 0
        fetch_fn = getattr(sync_queue, "list_eligible_pending", sync_queue.list_pending)
        record_fn = getattr(sync_queue, "record_attempt", None)
        try:
            pending_items = (
                fetch_fn(ignore_backoff=True)
                if force
                else fetch_fn()
            )
        except TypeError:
            pending_items = fetch_fn()

        for pending in pending_items:
            if self.save_assessment(pending):
                sync_queue.mark_synced(pending.session_id)
                flushed += 1
            elif callable(record_fn):
                record_fn(
                    pending.session_id,
                    error=self._last_error or "Firestore save_assessment returned False",
                )
        return flushed

    def pull_from_cloud(self, limit: int = 50) -> dict[str, int]:
        """Pull recent cloud documents into the local SQLite mirror via Firestore."""
        counts = {"assessments": 0, "alerts": 0, "on_call_roster": 0, "surgeons": 0}
        db = self._firestore_db
        if db is None:
            return counts

        def _stream_collection(name: str, max_docs: int | None = None) -> list[dict[str, Any]]:
            col = db.collection(name)
            if not hasattr(col, "stream"):
                return []
            query_obj = col.limit(max_docs) if max_docs and hasattr(col, "limit") else col
            docs = []
            for snap in query_obj.stream():
                data = snap.to_dict() if hasattr(snap, "to_dict") else None
                if isinstance(data, dict):
                    docs.append(data)
            return docs

        try:
            with self._connect() as conn:
                for raw in _stream_collection("surgeons"):
                    profile = SurgeonProfile.model_validate(raw)
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO surgeons_store (surgeon_id, payload_json)
                        VALUES (?, ?)
                        """,
                        (profile.surgeon_id, profile.model_dump_json()),
                    )
                    counts["surgeons"] += 1

                for raw in _stream_collection("on_call_roster"):
                    entry = RosterEntry.model_validate(raw)
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO on_call_roster_store
                            (roster_id, payload_json, shift_start_utc)
                        VALUES (?, ?, ?)
                        """,
                        (
                            entry.roster_id,
                            entry.model_dump_json(),
                            entry.shift_start_utc.isoformat(),
                        ),
                    )
                    counts["on_call_roster"] += 1

                for raw in _stream_collection("assessments", max_docs=max(1, limit)):
                    res = AssessmentResult.model_validate(raw)
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO assessments_store
                            (session_id, surgeon_id, payload_json, created_at_utc)
                        VALUES (?, ?, ?, ?)
                        """,
                        (
                            res.session_id,
                            res.surgeon_id,
                            res.model_dump_json(),
                            res.created_at_utc.isoformat(),
                        ),
                    )
                    counts["assessments"] += 1

                for raw in _stream_collection("alerts", max_docs=max(1, limit)):
                    alert = AlertRecord.model_validate(raw)
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO alerts_store
                            (alert_id, session_id, acknowledged, payload_json, created_at_utc)
                        VALUES (?, ?, ?, ?, ?)
                        """,
                        (
                            alert.alert_id,
                            alert.session_id,
                            1 if alert.acknowledged else 0,
                            alert.model_dump_json(),
                            alert.created_at_utc.isoformat(),
                        ),
                    )
                    counts["alerts"] += 1
                conn.commit()
        except Exception as exc:  # pragma: no cover - network/schema resilience
            LOGGER.warning("Firestore pull_from_cloud failed: %s", exc)
            self._last_error = str(exc)
        return counts

    def seed_demo_data_if_empty(self, *, pull_cloud: bool = True) -> None:
        """Populate default hospital surgeons & on-call shifts when running cold/offline."""
        if pull_cloud and self.cloud_enabled:
            self.pull_from_cloud(limit=50)
        if not self.list_surgeons():
            demo_surgeons = [
                SurgeonProfile(
                    surgeon_id="surgeon-demo-01",
                    display_name="Dr. Tariq El-Mansour",
                    specialty="cardiac",
                    role="surgeon",
                    email="tariq.mansour@chiron-demo.local",
                ),
                SurgeonProfile(
                    surgeon_id="surg-cardiac-02",
                    display_name="Dr. Nadia Hassan",
                    specialty="cardiac",
                    role="surgeon",
                    email="nadia.hassan@chiron-demo.local",
                ),
                SurgeonProfile(
                    surgeon_id="surg-neuro-03",
                    display_name="Dr. Kareem Adel",
                    specialty="neuro",
                    role="surgeon",
                    email="kareem.adel@chiron-demo.local",
                ),
                SurgeonProfile(
                    surgeon_id="sup-admin-01",
                    display_name="Dr. Laila Farouk (OR Chief)",
                    specialty="cardiac",
                    role="supervisor",
                    email="or.chief@chiron-demo.local",
                ),
            ]
            for s in demo_surgeons:
                self.upsert_surgeon(s)

        if not self.list_roster():
            now = datetime.now(UTC)
            demo_roster = [
                RosterEntry(
                    roster_id="roster-cardiac-01",
                    surgeon_id="surgeon-demo-01",
                    display_name="Dr. Tariq El-Mansour",
                    specialty="cardiac",
                    shift_start_utc=now - timedelta(hours=2),
                    shift_end_utc=now + timedelta(hours=10),
                    available=True,
                ),
                RosterEntry(
                    roster_id="roster-cardiac-02",
                    surgeon_id="surg-cardiac-02",
                    display_name="Dr. Nadia Hassan",
                    specialty="cardiac",
                    shift_start_utc=now - timedelta(hours=1),
                    shift_end_utc=now + timedelta(hours=11),
                    available=True,
                ),
                RosterEntry(
                    roster_id="roster-neuro-03",
                    surgeon_id="surg-neuro-03",
                    display_name="Dr. Kareem Adel",
                    specialty="neuro",
                    shift_start_utc=now - timedelta(hours=1),
                    shift_end_utc=now + timedelta(hours=11),
                    available=True,
                ),
            ]
            for item in demo_roster:
                self.upsert_roster_entry(item)
