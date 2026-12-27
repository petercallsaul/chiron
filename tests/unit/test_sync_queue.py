from datetime import UTC, datetime
from pathlib import Path

from chiron.core.schemas import AssessmentResult, ReadinessState
from chiron.core.sync_queue import OfflineSyncQueue


def _make_result(
    session_id: str,
    readiness: ReadinessState = ReadinessState.FIT,
) -> AssessmentResult:
    return AssessmentResult(
        session_id=session_id,
        surgeon_id="surg-007",
        readiness=readiness,
        composite_score=0.12 if readiness == ReadinessState.FIT else 0.80,
        verdicts=[],
        reasons=["All signals nominal"] if readiness == ReadinessState.FIT else ["Critical vitals"],
        retest_recommended_sec=None,
        replacement_surgeon_id=None,
        created_at_utc=datetime(2026, 11, 11, 10, 0, tzinfo=UTC),
    )


def test_offline_sync_queue_persists_and_marks_synced(tmp_path: Path):
    db_path = tmp_path / "queue.db"
    queue = OfflineSyncQueue(db_path)

    r1 = _make_result("sess-1", ReadinessState.FIT)
    r2 = _make_result("sess-2", ReadinessState.UNFIT)
    queue.enqueue_assessment(r1)
    queue.enqueue_assessment(r1)  # idempotent duplicate
    queue.enqueue_assessment(r2)

    assert queue.count_pending() == 2

    # Re-open from disk to prove durability across restarts
    reopened = OfflineSyncQueue(db_path)
    pending = reopened.list_pending()
    assert [item.session_id for item in pending] == ["sess-1", "sess-2"]

    reopened.mark_synced("sess-1")
    assert reopened.count_pending() == 1
    assert [item.session_id for item in reopened.list_pending()] == ["sess-2"]


def test_offline_sync_queue_retry_backoff(tmp_path: Path):
    db_path = tmp_path / "queue_backoff.db"
    queue = OfflineSyncQueue(db_path)

    res = _make_result("sess-retry", ReadinessState.FIT)
    queue.enqueue_assessment(res)

    # Immediately eligible
    eligible = queue.list_eligible_pending()
    assert len(eligible) == 1
    assert eligible[0].session_id == "sess-retry"

    # Record a failed attempt
    queue.record_attempt("sess-retry", error="Connection refused")

    # With retry_count=1, exponential backoff prevents immediate re-sync
    eligible_after_failure = queue.list_eligible_pending(backoff_base_sec=5.0)
    assert len(eligible_after_failure) == 0

    # Still listed in full list_pending
    assert len(queue.list_pending()) == 1

    # But with ignore_backoff=True (manual flush), it is immediately returned
    assert len(queue.list_eligible_pending(ignore_backoff=True)) == 1


def test_offline_sync_queue_naive_timestamp_and_concurrency(tmp_path: Path):
    import concurrent.futures
    import sqlite3

    db_path = tmp_path / "queue_concurrent.db"
    queue = OfflineSyncQueue(db_path)

    # Insert a row with a naive ISO timestamp (no +00:00) into SQLite directly
    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO assessment_queue
                (session_id, payload_json, created_at_utc, synced, retry_count, last_attempt_utc)
            VALUES (?, ?, ?, 0, 1, '2026-11-12T10:00:00')
            """,
            ("sess-naive", _make_result("sess-naive").model_dump_json(), "2026-11-12T09:00:00"),
        )
        conn.commit()

    # list_eligible_pending should not raise TypeError when parsing naive timestamp
    eligible = queue.list_eligible_pending()
    assert len(eligible) == 1
    assert eligible[0].session_id == "sess-naive"

    # Multi-threaded concurrent enqueue
    def _enqueue(i: int):
        res = _make_result(f"sess-thread-{i}")
        queue.enqueue_assessment(res)

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as executor:
        list(executor.map(_enqueue, range(10)))

    assert queue.count_pending() == 11
