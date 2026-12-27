"""Durable SQLite offline queue for assessment results awaiting Firestore sync."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from chiron.core.schemas import AssessmentResult


class OfflineSyncQueue:
    """Persists completed screening results locally until cloud sync succeeds."""

    def __init__(self, db_path: Path | str) -> None:
        self._db_path = Path(db_path)
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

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
                CREATE TABLE IF NOT EXISTS assessment_queue (
                    session_id TEXT PRIMARY KEY,
                    payload_json TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL,
                    synced INTEGER NOT NULL DEFAULT 0,
                    synced_at_utc TEXT,
                    retry_count INTEGER NOT NULL DEFAULT 0,
                    last_attempt_utc TEXT,
                    last_error TEXT
                )
                """
            )
            for col in (
                "retry_count INTEGER NOT NULL DEFAULT 0",
                "last_attempt_utc TEXT",
                "last_error TEXT",
            ):
                try:
                    conn.execute(f"ALTER TABLE assessment_queue ADD COLUMN {col}")
                except sqlite3.OperationalError:
                    pass
            conn.commit()

    def enqueue_assessment(self, result: AssessmentResult) -> None:
        """Store an assessment result idempotently keyed by session_id."""
        payload_json = result.model_dump_json()
        created_at = result.created_at_utc.isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO assessment_queue
                    (session_id, payload_json, created_at_utc, synced)
                VALUES (?, ?, ?, 0)
                """,
                (result.session_id, payload_json, created_at),
            )
            conn.commit()

    def record_attempt(self, session_id: str, error: str | None = None) -> None:
        """Record a sync attempt failure, incrementing retry count and timestamping."""
        now_iso = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE assessment_queue
                SET retry_count = retry_count + 1,
                    last_attempt_utc = ?,
                    last_error = ?
                WHERE session_id = ?
                """,
                (now_iso, error, session_id),
            )
            conn.commit()

    def list_pending(self) -> list[AssessmentResult]:
        """Return all unsynced assessments in FIFO creation order."""
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT payload_json FROM assessment_queue
                WHERE synced = 0
                ORDER BY rowid ASC
                """
            ).fetchall()
        results: list[AssessmentResult] = []
        for row in rows:
            try:
                results.append(AssessmentResult.model_validate_json(row[0]))
            except Exception:
                pass
        return results

    def list_eligible_pending(
        self,
        max_retries: int = 10,
        backoff_base_sec: float = 2.0,
        max_backoff_sec: float = 300.0,
        ignore_backoff: bool = False,
    ) -> list[AssessmentResult]:
        """Return unsynced assessments whose exponential retry backoff has elapsed."""
        now = datetime.now(UTC)
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT session_id, payload_json, retry_count, last_attempt_utc
                FROM assessment_queue
                WHERE synced = 0
                ORDER BY rowid ASC
                """
            ).fetchall()

        eligible: list[AssessmentResult] = []
        for _sid, payload_json, retry_count, last_attempt_str in rows:
            if not ignore_backoff:
                if retry_count >= max_retries:
                    continue
                if retry_count > 0 and last_attempt_str:
                    try:
                        last_attempt = datetime.fromisoformat(last_attempt_str)
                        if last_attempt.tzinfo is None:
                            last_attempt = last_attempt.replace(tzinfo=UTC)
                        backoff_sec = min(max_backoff_sec, backoff_base_sec ** min(retry_count, 8))
                        if (now - last_attempt).total_seconds() < backoff_sec:
                            continue
                    except (ValueError, TypeError):
                        pass
            try:
                eligible.append(AssessmentResult.model_validate_json(payload_json))
            except Exception:
                pass
        return eligible

    def mark_synced(self, session_id: str) -> None:
        """Mark an assessment record as synced to cloud storage."""
        synced_at = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE assessment_queue
                SET synced = 1, synced_at_utc = ?
                WHERE session_id = ?
                """,
                (synced_at, session_id),
            )
            conn.commit()

    def count_pending(self) -> int:
        """Count unsynced assessment records."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) FROM assessment_queue WHERE synced = 0"
            ).fetchone()
        return int(row[0]) if row else 0
