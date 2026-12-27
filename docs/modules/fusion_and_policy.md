# Chiron Module Guide: Multi-Signal Fusion Engine & Response Policy (`chiron.fusion`)

> **Audience:** High-school STEM capstone presentation & science-fair defense  
> **Scope:** Decision-support fusion (`src/chiron/fusion/fusion_engine.py`), 4-part response policy (`src/chiron/fusion/response_policy.py`), and `<= 90 s` protocol orchestrator (`src/chiron/api/screening_runner.py`).

---

## 1. What This Module Does

Instead of training one giant "black-box" neural network that guesses whether a surgeon is ready, **Chiron** keeps each biological measurement independent and combines them through **transparent, auditable clinical rules** defined in [`config/chiron_thresholds.yaml`](../../config/chiron_thresholds.yaml):

1. **Per-signal evaluators** turn each sensor/model output into a normalized **`SignalVerdict`** (`OK`, `WARN`, `FAIL`, `UNCERTAIN`, or `MISSING`) with plain-English `reasons` and numeric `metrics`.
2. **`fuse_screening_signals()`** computes a weighted risk score between `0.0` and `1.0` and applies hard clinical safety overrides to decide **`FIT`**, **`CAUTION`**, or **`UNFIT`**.
3. **`apply_response_policy()`** enforces all four post-screening safety actions automatically.

---

## 2. Why Separate Models + Transparent Rules?

- **Explainability for OR teams:** A supervisor never sees just a mysterious "62% risk" number — every verdict lists exact reasons (e.g., `"Borderline SpO2 94.0% < 95.0%"` or `"Signal 'tremor' marked UNCERTAIN"`).
- **Zero silent failures:** If a sensor disconnects (`MISSING`) or camera and gyroscope disagree (`UNCERTAIN`), that uncertainty is explicitly added to `reasons` and prevents a false `FIT` clearance.
- **No single point of calibration error:** Updating `chiron_thresholds.yaml` tunes clinical cutoff rules without retraining any ML classifier.

---

## 3. Key Formulas & YAML Thresholds

### Weighted Risk Score (`config/chiron_thresholds.yaml`)
```
composite_score = 0.30 * S_fatigue + 0.20 * S_stress + 0.25 * S_vitals + 0.25 * S_tremor
```
where each signal risk score $S_i \in [0, 1]$ is mapped from its signal status:
- **`OK`**: `<= 0.30` (`0.05` for nominal vitals/tremor)
- **`MISSING` / `UNCERTAIN`**: `0.45` (elevates composite risk and increments missing/uncertain counter)
- **`WARN`**: `0.50` to `0.74` (`0.58` for rule-based vitals/tremor warnings)
- **`FAIL`**: `>= 0.85` (`0.92` for tremor failure, `0.95` for critical vitals failure)

### Readiness Decision Rules
- **`UNFIT`** (no immediate OR clearance) if ANY holds:
  - `composite_score >= 0.65` (`unfit_score_threshold`)
  - Critical vitals breach (`hard_unfit_on_critical_vitals: true` with SpO2 `< 92.0%`, HR `< 48` or `>= 115 bpm`, or skin temp `< 32.0 C` / `>= 37.8 C`)
  - Tremor `FAIL` (4–12 Hz `gyro_band_power >= 0.20` or `camera_band_energy >= 0.20`)
  - Fatigue `FAIL` (PERCLOS `>= 30%`, yawns `>= 4`, or severe classifier/head droop failure)
- **`CAUTION`** (rest + timed re-test after `retest_cooldown_sec = 900 s` / 15 min) if not `UNFIT` and ANY holds:
  - `composite_score >= 0.35` (`caution_score_threshold`)
  - Any signal is `WARN` or `FAIL`
  - Count of `UNCERTAIN` + `MISSING` signals `>= 1` (`max_uncertain_before_caution: 1`)
- **`FIT`** otherwise (all 4 signals valid and within safe clinical bounds).

### Four-Part Response Policy (`apply_response_policy`)
1. **Audit Log:** Every completed screening writes an event record to `chiron_events.jsonl` and enqueues `AssessmentResult` into `OfflineSyncQueue` (`chiron_local.db`), marking `synced` once saved remotely.
2. **Display with Reasons:** Every `SignalVerdict` + composite explanation appears on the Kiosk result banner and Supervisor History table.
3. **`CAUTION` Action:** Sets `retest_recommended_sec = 900` (15 min) and shows a live countdown timer recommending rest away from surgical duties.
4. **`UNFIT` Action:** Calls `select_replacement_surgeon()` (matching the unfit surgeon's specialty first among active, `available=true` `on_call_roster` shifts, then falling back to longest remaining available shift) and creates an `AlertRecord` that triggers FCM push notification + optional SMTP email in Cloud Functions.

---

## 4. How It Is Tested

- `tests/unit/test_fusion_engine.py`: Verifies `FIT`, `CAUTION`, hard-override `UNFIT` on hypoxemia (`SpO2 < 92%`), missing-signal handling (`MISSING` never silently gives `FIT`), tremor `UNCERTAIN` flagging, and deterministic `0.30/0.20/0.25/0.25` weighting.
- `tests/unit/test_response_policy.py`: Verifies offline audit logging, 15-minute `CAUTION` cooldown assignment, specialty-first `on_call_roster` replacement selection, and `AlertRecord` creation on `UNFIT`.
- `tests/integration/test_screening_flow.py`: Exercises the full `CONSENT -> QUALITY_GATE -> BASELINE -> TREMOR -> ALERTNESS -> RESULT` FastAPI protocol with simulated defects and failure profiles.

---

## 5. Likely Judge Questions & Answers

**Q: Why use weighted rule-based fusion instead of training one deep neural network on all sensors?**  
*A:* Surgical safety tools must explain *why* someone was flagged. Separate signal models plus weighted threshold rules let judges and clinicians audit the exact sensor reading (for example, SpO2 below `92%` or 6.5 Hz tremor power `>= 0.20`) that caused `CAUTION` or `UNFIT`.

**Q: What stops a broken sensor or disconnected webcam from falsely passing a tired surgeon as `FIT`?**  
*A:* `fuse_screening_signals()` assigns every missing or disagreeing signal a `0.45` risk score and increments `uncertain_or_missing`. Because `max_uncertain_before_caution` is `1`, even a single `MISSING` or `UNCERTAIN` signal guarantees the result cannot be `FIT`.

**Q: Is this an automated medical diagnosis or firing tool?**  
*A:* No. Chiron screens only **acute pre-op state** (alertness, stress delta, vitals, steadiness) right before surgery as decision support, recommending a 15-minute rest/re-test for `CAUTION` or notifying the OR supervisor with an on-call replacement option for `UNFIT`.
