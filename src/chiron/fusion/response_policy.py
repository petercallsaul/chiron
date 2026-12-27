"""Response policy orchestrator: logging, rest/re-test, alerts, & on-call replacement."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Protocol

from pydantic import BaseModel

from chiron.core.config_loader import ChironThresholdsConfig
from chiron.core.logging_utils import AssessmentLogger
from chiron.core.schemas import AlertRecord, AssessmentResult, ReadinessState, RosterEntry, utc_now
from chiron.core.sync_queue import OfflineSyncQueue


class CloudSyncSink(Protocol):
    """Protocol implemented by FirebaseClient and in-memory test doubles."""

    def save_assessment(self, result: AssessmentResult) -> bool:
        """Persist AssessmentResult to cloud or local mirror."""

    def create_alert(self, alert: AlertRecord) -> bool:
        """Create an AlertRecord document triggering supervisor notification."""


class PolicyOutcome(BaseModel):
    """Auditable outcome returned by `apply_response_policy`."""

    result: AssessmentResult
    alert: AlertRecord | None = None
    rest_message: str | None = None
    logged: bool = False
    synced_to_cloud: bool = False


def select_replacement_surgeon(
    roster: list[RosterEntry],
    *,
    excluded_surgeon_id: str,
    specialty: str | None = None,
    at_utc: datetime | None = None,
) -> RosterEntry | None:
    """Pick an available on-call surgeon from Firestore/local roster, matching specialty first."""
    now = at_utc or utc_now()
    candidates = [
        entry
        for entry in roster
        if entry.available
        and entry.surgeon_id != excluded_surgeon_id
        and entry.shift_start_utc <= now <= entry.shift_end_utc
    ]
    if not candidates:
        return None

    if specialty:
        target_spec = specialty.strip().lower()
        same_specialty = [
            entry for entry in candidates if entry.specialty.strip().lower() == target_spec
        ]
        if same_specialty:
            same_specialty.sort(key=lambda e: (e.shift_end_utc, e.surgeon_id), reverse=True)
            return same_specialty[0]

    candidates.sort(key=lambda e: (e.shift_end_utc, e.surgeon_id), reverse=True)
    return candidates[0]


def apply_response_policy(
    result: AssessmentResult,
    *,
    roster: list[RosterEntry],
    thresholds: ChironThresholdsConfig,
    sync_queue: OfflineSyncQueue,
    event_logger: AssessmentLogger,
    cloud_client: CloudSyncSink | None = None,
    surgeon_specialty: str | None = None,
) -> PolicyOutcome:
    """Execute all 4 Chiron response policies on a completed AssessmentResult."""
    rest_message: str | None = None
    alert: AlertRecord | None = None

    if result.readiness == ReadinessState.CAUTION:
        cooldown = result.retest_recommended_sec
        if cooldown is None:
            cooldown = int(thresholds.assessment.retest_cooldown_sec)
            result.retest_recommended_sec = cooldown
        rest_message = (
            f"Recommend rest before operating and timed re-test in {cooldown // 60} min "
            f"({cooldown} s)."
        )
    elif result.readiness == ReadinessState.UNFIT:
        replacement = select_replacement_surgeon(
            roster,
            excluded_surgeon_id=result.surgeon_id,
            specialty=surgeon_specialty,
            at_utc=result.created_at_utc,
        )
        if replacement is not None:
            result.replacement_surgeon_id = replacement.surgeon_id
            result.replacement_surgeon_name = replacement.display_name or replacement.surgeon_id
        alert = AlertRecord(
            alert_id=f"alert-{uuid.uuid4().hex[:12]}",
            session_id=result.session_id,
            surgeon_id=result.surgeon_id,
            readiness=result.readiness,
            reasons=list(result.reasons),
            replacement_surgeon_id=result.replacement_surgeon_id,
            replacement_surgeon_name=result.replacement_surgeon_name,
            acknowledged=False,
            fcm_dispatched=False,
            email_dispatched=False,
            created_at_utc=utc_now(),
        )

    # Policy 1: Always log result + per-signal reasons and enqueue idempotently offline
    event_logger.log_assessment_event(
        result.session_id,
        "RESULT",
        {
            "surgeon_id": result.surgeon_id,
            "readiness": result.readiness.value,
            "composite_score": result.composite_score,
            "reasons": result.reasons,
            "retest_recommended_sec": result.retest_recommended_sec,
            "replacement_surgeon_id": result.replacement_surgeon_id,
        },
    )
    sync_queue.enqueue_assessment(result)

    synced = False
    if cloud_client is not None:
        synced = bool(cloud_client.save_assessment(result))
        if synced:
            sync_queue.mark_synced(result.session_id)
        if alert is not None:
            cloud_client.create_alert(alert)

    return PolicyOutcome(
        result=result,
        alert=alert,
        rest_message=rest_message,
        logged=True,
        synced_to_cloud=synced,
    )
