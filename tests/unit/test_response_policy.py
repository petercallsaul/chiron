"""TDD unit tests for Chiron 4-part response policy & on-call replacement selection."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

from chiron.core.config_loader import load_thresholds_config
from chiron.core.logging_utils import AssessmentLogger
from chiron.core.schemas import AssessmentResult, ReadinessState, RosterEntry
from chiron.core.sync_queue import OfflineSyncQueue
from chiron.fusion.response_policy import apply_response_policy, select_replacement_surgeon


class _FakeCloudSink:
    def __init__(self) -> None:
        self.assessments: list[AssessmentResult] = []
        self.alerts: list = []

    def save_assessment(self, result: AssessmentResult) -> bool:
        self.assessments.append(result)
        return True

    def create_alert(self, alert) -> bool:
        self.alerts.append(alert)
        return True


def _sample_roster(now: datetime) -> list[RosterEntry]:
    return [
        RosterEntry(
            roster_id="r-1",
            surgeon_id="surg-unfit",
            display_name="Dr. Tariq",
            specialty="cardiac",
            shift_start_utc=now - timedelta(hours=2),
            shift_end_utc=now + timedelta(hours=6),
            available=True,
        ),
        RosterEntry(
            roster_id="r-2",
            surgeon_id="surg-neuro",
            display_name="Dr. Nadia",
            specialty="neuro",
            shift_start_utc=now - timedelta(hours=2),
            shift_end_utc=now + timedelta(hours=6),
            available=True,
        ),
        RosterEntry(
            roster_id="r-3",
            surgeon_id="surg-cardiac-backup",
            display_name="Dr. Kareem",
            specialty="cardiac",
            shift_start_utc=now - timedelta(hours=1),
            shift_end_utc=now + timedelta(hours=5),
            available=True,
        ),
        RosterEntry(
            roster_id="r-4",
            surgeon_id="surg-busy",
            display_name="Dr. Omar",
            specialty="cardiac",
            shift_start_utc=now - timedelta(hours=1),
            shift_end_utc=now + timedelta(hours=5),
            available=False,
        ),
    ]


def test_select_replacement_surgeon_prefers_matching_specialty():
    now = datetime.now(UTC)
    roster = _sample_roster(now)
    picked = select_replacement_surgeon(
        roster,
        excluded_surgeon_id="surg-unfit",
        specialty="cardiac",
        at_utc=now,
    )
    assert picked is not None
    assert picked.surgeon_id == "surg-cardiac-backup"


def test_apply_response_policy_caution_and_unfit_paths(tmp_path: Path, thresholds_path: Path):
    cfg = load_thresholds_config(thresholds_path)
    now = datetime.now(UTC)
    roster = _sample_roster(now)
    sync_queue = OfflineSyncQueue(tmp_path / "sync.db")
    event_logger = AssessmentLogger(tmp_path / "events.jsonl")
    cloud = _FakeCloudSink()

    # 1) CAUTION -> logged, synced, rest recommendation attached, NO alert emitted
    caution_res = AssessmentResult(
        session_id="sess-caution",
        surgeon_id="surg-unfit",
        readiness=ReadinessState.CAUTION,
        composite_score=0.42,
        reasons=["PERCLOS elevated"],
    )
    caution_outcome = apply_response_policy(
        caution_res,
        roster=roster,
        surgeon_specialty="cardiac",
        thresholds=cfg,
        sync_queue=sync_queue,
        event_logger=event_logger,
        cloud_client=cloud,
    )
    assert caution_outcome.result.retest_recommended_sec == cfg.assessment.retest_cooldown_sec
    assert caution_outcome.alert is None
    assert len(cloud.assessments) == 1
    assert len(cloud.alerts) == 0

    # 2) UNFIT -> supervisor alert + replacement surgeon assigned
    unfit_res = AssessmentResult(
        session_id="sess-unfit",
        surgeon_id="surg-unfit",
        readiness=ReadinessState.UNFIT,
        composite_score=0.88,
        reasons=["6.5 Hz hand tremor exceeded limit"],
    )
    unfit_outcome = apply_response_policy(
        unfit_res,
        roster=roster,
        surgeon_specialty="cardiac",
        thresholds=cfg,
        sync_queue=sync_queue,
        event_logger=event_logger,
        cloud_client=cloud,
    )
    assert unfit_outcome.result.replacement_surgeon_id == "surg-cardiac-backup"
    assert unfit_outcome.alert is not None
    assert unfit_outcome.alert.replacement_surgeon_id == "surg-cardiac-backup"
    assert unfit_outcome.alert.readiness == ReadinessState.UNFIT
    assert len(cloud.alerts) == 1
    assert (tmp_path / "events.jsonl").exists()
