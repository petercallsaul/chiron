"""Comprehensive scenario test runner for Chiron.

Proves that screening outputs change predictably as sensor inputs change
across clinical and operational test scenarios:
1. Nominal baseline -> FIT
2. Eye fatigue & drooping -> CAUTION (15-min rest cooldown)
3. 6.5 Hz hand tremor -> UNFIT (alert + on-call replacement)
4. Critical hypoxemia & tachycardia -> UNFIT (critical vitals breach)
5. Sensor uncertainty / degraded signal -> UNCERTAIN
6. C5 quality gate defect recovery -> Blocks until cleared, then proceeds
7. C6 rPPG disagreement (when enabled) -> UNCERTAIN
"""

from __future__ import annotations

import argparse
import gc
import json
import logging
import os
import shutil
import sys
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

import requests
import yaml

LOGGER = logging.getLogger("chiron.scenarios")


@dataclass
class ScenarioResult:
    """Outcome of an individual scenario run."""

    scenario_key: str
    scenario_name: str
    expected_readiness: str
    actual_readiness: str = "UNKNOWN"
    composite_score: float = 0.0
    passed: bool = False
    replacement_surgeon_id: str | None = None
    retest_recommended_sec: int | None = None
    reasons: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    duration_sec: float = 0.0

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


SCENARIO_CONFIGS: dict[str, dict[str, Any]] = {
    "nominal_fit": {
        "name": "Scenario 1: Nominal Baseline",
        "profile": "fit",
        "defect": "none",
        "expected_readiness": "FIT",
    },
    "fatigue_caution": {
        "name": "Scenario 2: Severe Eye Fatigue & Droop",
        "profile": "caution_fatigue",
        "defect": "none",
        "expected_readiness": "CAUTION",
    },
    "tremor_unfit": {
        "name": "Scenario 3: 6.5 Hz Pathological Wrist Tremor",
        "profile": "unfit_tremor",
        "defect": "none",
        "expected_readiness": "UNFIT",
    },
    "vitals_unfit": {
        "name": "Scenario 4: Critical Hypoxemia (SpO2 89.5%) & Tachycardia",
        "profile": "unfit_vitals",
        "defect": "none",
        "expected_readiness": "UNFIT",
    },
    "sensor_uncertain": {
        "name": "Scenario 5: Degraded Sensor Quality / Disagreement",
        "profile": "uncertain",
        "defect": "none",
        "expected_readiness": "CAUTION (UNCERTAIN Signals)",
    },
    "c5_quality_gate_recovery": {
        "name": "Scenario 6: C5 Quality Gate Defect Recovery (Low Lighting)",
        "profile": "fit",
        "defect": "dark",
        "expected_readiness": "FIT",
    },
    "rppg_disagreement_uncertain": {
        "name": "Scenario 7: C6 rPPG Disagreement -> UNCERTAIN",
        "profile": "uncertain",
        "defect": "none",
        "expected_readiness": "CAUTION (UNCERTAIN Signals)",
        "requires_rppg": True,
    },
}


def _run_client_flow(
    client: Any,
    *,
    surgeon_id: str,
    profile: str,
    defect: str = "none",
    time_scale: float = 0.005,
    timeout_sec: float = 8.0,
    verify_quality_gate_blocked: bool = False,
) -> dict[str, Any]:
    """Execute session lifecycle against TestClient or requests.Session."""
    res_prof = client.post(
        "/api/v1/mock/profile",
        json={"profile": profile, "camera_defect": defect},
    )
    assert res_prof.status_code == 200, f"Profile switch failed: {res_prof.text}"

    res_start = client.post(
        "/api/v1/session/start",
        json={"surgeon_id": surgeon_id, "time_scale": time_scale},
    )
    assert res_start.status_code == 200, f"Session start failed: {res_start.text}"
    session_id = res_start.json()["session_id"]

    res_consent = client.post(
        "/api/v1/session/consent",
        json={"session_id": session_id, "accepted": True},
    )
    assert res_consent.status_code == 200, f"Consent failed: {res_consent.text}"

    start_time = time.monotonic()
    deadline = start_time + timeout_sec
    cleared = False
    blocked_observed = False

    while time.monotonic() < deadline:
        res_cur = client.get("/api/v1/session/current")
        assert res_cur.status_code == 200
        data = res_cur.json()

        if verify_quality_gate_blocked and not cleared and data:
            qg = data.get("quality_gate")
            qg_failed = isinstance(qg, dict) and qg.get("passed") is False
            if data.get("stage") == "QUALITY_GATE" and qg_failed:
                blocked_observed = True
                client.post(
                    "/api/v1/mock/profile",
                    json={"profile": profile, "camera_defect": "none"},
                )
                cleared = True

        if data and data.get("stage") == "RESULT" and data.get("result"):
            if verify_quality_gate_blocked and not blocked_observed:
                raise AssertionError(
                    "C5 quality gate did not block at stage='QUALITY_GATE' with passed=False"
                )
            data["_quality_gate_blocked_verified"] = blocked_observed
            return data
        time.sleep(0.04)

    raise TimeoutError(f"Session {session_id} did not complete within {timeout_sec}s")


def execute_scenario(
    client: Any,
    scenario_key: str,
    *,
    surgeon_id: str = "surgeon-demo-01",
    time_scale: float = 0.005,
    timeout_sec: float = 8.0,
) -> ScenarioResult:
    """Run an individual scenario and check against specifications."""
    if scenario_key not in SCENARIO_CONFIGS:
        raise ValueError(f"Unknown scenario: {scenario_key}")

    cfg = SCENARIO_CONFIGS[scenario_key]
    result = ScenarioResult(
        scenario_key=scenario_key,
        scenario_name=cfg["name"],
        expected_readiness=cfg["expected_readiness"],
    )

    t0 = time.monotonic()
    try:
        verify_qg = scenario_key == "c5_quality_gate_recovery"
        session_data = _run_client_flow(
            client,
            surgeon_id=surgeon_id,
            profile=cfg["profile"],
            defect=cfg["defect"],
            time_scale=time_scale,
            timeout_sec=timeout_sec,
            verify_quality_gate_blocked=verify_qg,
        )
        res_payload = session_data["result"]
        result.actual_readiness = res_payload["readiness"]
        result.composite_score = res_payload.get("composite_score", 0.0)
        result.replacement_surgeon_id = res_payload.get("replacement_surgeon_id")
        result.retest_recommended_sec = res_payload.get("retest_recommended_sec")
        result.reasons = res_payload.get("reasons", [])

        # Validate scenario rules
        if scenario_key == "nominal_fit":
            result.passed = (
                result.actual_readiness == "FIT"
                and result.replacement_surgeon_id is None
                and result.composite_score < 0.35
            )
        elif scenario_key == "fatigue_caution":
            result.passed = (
                result.actual_readiness == "CAUTION"
                and result.retest_recommended_sec == 900
            )
        elif scenario_key == "tremor_unfit":
            result.passed = (
                result.actual_readiness == "UNFIT"
                and result.replacement_surgeon_id is not None
            )
        elif scenario_key == "vitals_unfit":
            vitals_breach = any(
                "hypoxemia" in r.lower() or "tachycardia" in r.lower()
                for r in result.reasons
            )
            result.passed = result.actual_readiness == "UNFIT" and vitals_breach
        elif scenario_key == "sensor_uncertain":
            has_uncertain = any("uncertain" in r.lower() for r in result.reasons)
            result.passed = (result.actual_readiness in ("CAUTION", "UNCERTAIN")) and has_uncertain
        elif scenario_key == "c5_quality_gate_recovery":
            qg_verified = bool(session_data.get("_quality_gate_blocked_verified"))
            result.passed = qg_verified and result.actual_readiness == "FIT"
            if qg_verified:
                result.notes.append(
                    "Verified quality_gate blocked (stage=QUALITY_GATE) before defect cleared."
                )
        elif scenario_key == "rppg_disagreement_uncertain":
            has_rppg_uncertain = any(
                "rppg" in r.lower() and "uncertain" in r.lower()
                for r in result.reasons
            )
            readiness_ok = result.actual_readiness in ("CAUTION", "UNCERTAIN")
            result.passed = readiness_ok and has_rppg_uncertain

    except Exception as exc:
        result.passed = False
        result.notes.append(f"Execution error: {exc}")
    finally:
        result.duration_sec = round(time.monotonic() - t0, 3)

    return result


def run_all_scenarios(
    client: Any,
    *,
    surgeon_id: str = "surgeon-demo-01",
    time_scale: float = 0.005,
    include_rppg: bool = False,
) -> list[ScenarioResult]:
    """Execute all defined scenarios sequentially."""
    results: list[ScenarioResult] = []
    for key, cfg in SCENARIO_CONFIGS.items():
        if cfg.get("requires_rppg") and not include_rppg:
            continue
        res = execute_scenario(
            client,
            scenario_key=key,
            surgeon_id=surgeon_id,
            time_scale=time_scale,
        )
        results.append(res)
    return results


class _RequestsWrapper:
    """Adapts requests.Session to FastAPI TestClient call syntax."""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.session = requests.Session()

    def get(self, path: str) -> requests.Response:
        return self.session.get(f"{self.base_url}{path}", timeout=15.0)

    def post(self, path: str, json: dict[str, Any] | None = None) -> requests.Response:
        return self.session.post(f"{self.base_url}{path}", json=json, timeout=15.0)


def _run_offline_mock_suite(scale: float) -> list[ScenarioResult]:
    """Run all default + rPPG scenarios in an isolated temporary workspace."""
    from fastapi.testclient import TestClient

    from chiron.api.server import create_app

    repo_root = Path(__file__).resolve().parents[1]
    prev_cred = os.environ.get("GOOGLE_APPLICATION_CREDENTIALS")
    prev_emu = os.environ.get("FIRESTORE_EMULATOR_HOST")
    os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = ""
    os.environ["FIRESTORE_EMULATOR_HOST"] = ""

    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmpdir:
            tmp = Path(tmpdir)
            app = create_app(db_path=tmp / "scenarios.db", mode="mock")
            with TestClient(app) as client:
                results = run_all_scenarios(client, time_scale=scale, include_rppg=False)

            rppg_cfg = tmp / "rppg_cfg"
            shutil.copytree(repo_root / "config", rppg_cfg)
            thresh_path = rppg_cfg / "chiron_thresholds.yaml"
            cfg_data = yaml.safe_load(thresh_path.read_text(encoding="utf-8"))
            cfg_data["rppg"]["enabled"] = True
            thresh_path.write_text(yaml.safe_dump(cfg_data), encoding="utf-8")

            rppg_app = create_app(
                config_dir=rppg_cfg,
                db_path=tmp / "scenarios_rppg.db",
                mode="mock",
            )
            with TestClient(rppg_app) as rppg_client:
                results.append(
                    execute_scenario(
                        rppg_client,
                        scenario_key="rppg_disagreement_uncertain",
                        time_scale=scale,
                    )
                )
            del app, rppg_app
            gc.collect()
        return results
    finally:
        if prev_cred is None:
            os.environ.pop("GOOGLE_APPLICATION_CREDENTIALS", None)
        else:
            os.environ["GOOGLE_APPLICATION_CREDENTIALS"] = prev_cred
        if prev_emu is None:
            os.environ.pop("FIRESTORE_EMULATOR_HOST", None)
        else:
            os.environ["FIRESTORE_EMULATOR_HOST"] = prev_emu


def main() -> int:
    parser = argparse.ArgumentParser(description="Chiron Clinical Scenario Runner")
    parser.add_argument(
        "--url",
        default=None,
        help="Base URL of running sidecar (e.g. http://127.0.0.1:8765)",
    )
    parser.add_argument("--json", action="store_true", help="Print JSON summary")
    parser.add_argument(
        "--scale",
        type=float,
        default=0.01,
        help="Session time acceleration factor",
    )
    args = parser.parse_args()

    if args.url:
        client = _RequestsWrapper(args.url)
        include_rppg = False
        try:
            cfg_res = client.get("/api/v1/config")
            if cfg_res.status_code == 200:
                include_rppg = bool(cfg_res.json().get("rppg", {}).get("enabled", False))
        except requests.RequestException:
            include_rppg = False
        results = run_all_scenarios(client, time_scale=args.scale, include_rppg=include_rppg)
    else:
        results = _run_offline_mock_suite(args.scale)

    if args.json:
        print(json.dumps([r.to_dict() for r in results], indent=2))
    else:
        width = 98
        print("=" * width)
        print("CHIRON SCENARIO TEST SUITE — CLINICAL INPUT/OUTPUT VERIFICATION")
        print("=" * width)
        print(f"{'Scenario Name':<55} | {'Expected':<25} | {'Actual':<8} | Status")
        print("-" * width)
        for r in results:
            status = "PASS" if r.passed else "FAIL"
            name_col = r.scenario_name[:55]
            exp_col = r.expected_readiness[:25]
            row = f"{name_col:<55} | {exp_col:<25} | {r.actual_readiness:<8} | {status}"
            print(row)
        print("=" * width)
        all_passed = all(r.passed for r in results)
        print(f"Overall Result: {'ALL PASSED' if all_passed else 'FAILED'}")

    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
