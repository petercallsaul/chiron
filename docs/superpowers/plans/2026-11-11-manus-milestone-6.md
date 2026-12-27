# Milestone 6: Contactless rPPG (C6), Pi Hardware Integration, Scenario Suite & Final Evidence Reports

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Complete the final milestone of the Chiron pre-operation surgeon screening system: implement C6 contactless heart rate (POS/CHROM rPPG cross-check), production Raspberry Pi 4 hardware scripts and I2C/CSI verification, full end-to-end scenario test runner proving outputs change as inputs change, all 6 evidence reports with honest benchmarks, and plain-English defense documentation for science fair judges.

**Architecture:** 
1. **C6 Contactless rPPG:** Computer vision module tracking forehead facial landmarks (MediaPipe Face Mesh / OpenCV skin segmentation), temporal color signal filtering in 0.7–3.5 Hz band (42–210 bpm), Plane-Orthogonal-to-Skin (POS) projection, peak power spectral density (PSD) extraction, and agreement checking against wristband MAX30102 HR.
2. **Raspberry Pi 4 Integration:** Systemd unit, hardware I2C probe (`0x68`, `0x57`, `0x48`, `0x49`), PiCamera2 CSI / OpenCV USB camera drivers, and dual-mode runtime launcher (`scripts/run_sidecar.py`).
3. **Scenario Test Harness:** Automated CLI (`scripts/run_scenarios.py`) and pytest integration suite simulating nominal, fatigue, tremor, critical hypoxemia, sensor disagreement, and C5 defect recovery.
4. **Final Evidence & Rubric Reports:** Automated report generator (`scripts/generate_evidence_reports.py`) producing Markdown reports for all 6 requirements, calibration, latency, and ML benchmarks.

**Tech Stack:** Python 3.11, OpenCV, NumPy, SciPy (signal processing & FFT), MediaPipe, FastAPI, SQLite / Cloud Firestore, Electron + React 18, Pytest.

**Spec:** `docs/canonical_identifiers.md`, `config/chiron_thresholds.yaml`, `config/hardware_pins.yaml`.

---

## Global Constraints
- `rppg.enabled: false` by default in `config/chiron_thresholds.yaml` (opt-in experimental cross-check; report lighting limitations honestly).
- Disagreement margin: `cross_check_margin_bpm: 12.0` vs wristband HR.
- Real hardware tests must be marked `@pytest.mark.hardware` so PC testing runs 100% offline via mock sensors without physical hardware.
- Privacy guarantee: raw video is never persisted to disk; only temporal blood volume pulse / RGB color signals and extracted HR are computed in memory.
- All 6 measurable requirements and evidence deliverables must be documented in `README.md` and `docs/reports/`.

---

## Tasks

### Task 1: Contactless rPPG Pipeline (`src/chiron/camera/rppg.py`)
- [ ] Write failing unit test `tests/unit/test_rppg.py` testing forehead ROI extraction, POS projection on synthetic pulse signals, 42–210 bpm clamping, and wristband cross-check disagreement logic.
- [ ] Implement `src/chiron/camera/rppg.py` with `RPPGResult`, `extract_forehead_roi`, `compute_pos_rppg_signal`, `estimate_hr_from_rppg_signal`, and `evaluate_rppg_cross_check`.
- [ ] Integrate rPPG into `src/chiron/api/screening_runner.py` and `src/chiron/fusion/fusion_engine.py` when `thresholds.rppg.enabled == True`.
- [ ] Run `pytest tests/unit/test_rppg.py tests/unit/test_fusion_engine.py -v` and `ruff check src/chiron/camera`.

### Task 2: Raspberry Pi 4 Hardware Integration & Setup Scripts
- [ ] Implement `scripts/setup_raspberry_pi.sh`: packages (`i2c-tools`, `python3-smbus2`, `python3-picamera2`), udev rules for non-root I2C/camera permissions, systemd service unit `chiron-sidecar.service`.
- [ ] Implement `scripts/verify_hardware.py`: scans I2C bus 1 (`0x68` MPU6050, `0x57` MAX30102, `0x48` ADS1115, `0x49` MAX30205) and camera (CSI PiCamera2 or USB OpenCV), running a 5 s sample test.
- [ ] Implement `scripts/run_sidecar.py`: CLI entrypoint supporting `--mode hardware|mock`, `--port`, `--host`, `--db`.
- [ ] Write `tests/unit/test_pi_hardware_scripts.py` verifying script arguments, I2C address checks, and mock fallbacks on PC.

### Task 3: Comprehensive Scenario Test Suite (`scripts/run_scenarios.py`)
- [ ] Implement `scripts/run_scenarios.py`: executes all 6 clinical scenarios against the running FastAPI sidecar or mock engine:
  1. Nominal baseline -> `FIT`
  2. Severe eye fatigue / drooping -> `CAUTION` with 15 min rest cooldown
  3. 6.5 Hz wrist tremor -> `UNFIT` with alert + on-call replacement
  4. Critical hypoxemia (SpO2 < 92%) & tachycardia -> `UNFIT` (critical vitals breach)
  5. Gyro vs camera tremor disagreement (> 0.12) -> `UNCERTAIN`
  6. rPPG vs wristband HR disagreement (> 12 bpm) -> `UNCERTAIN`
  7. C5 lighting defect (< 55 luma) -> Blocks until defect cleared
- [ ] Write integration test `tests/integration/test_scenario_suite.py` asserting that each scenario produces the exact expected readiness state, composite score bounds, and specific reason strings.

### Task 4: Evidence Deliverables & Benchmark Reports (`docs/reports/`)
- [ ] Implement `scripts/generate_evidence_reports.py`: calculates and exports:
  - `docs/reports/fatigue_model_evidence.md`
  - `docs/reports/stress_model_evidence.md`
  - `docs/reports/rppg_benchmark_report.md` (UBFC-rPPG / PURE error analysis, POS vs CHROM, SNR, lighting limitations)
  - `docs/reports/sensor_calibration_report.md`
  - `docs/reports/sensor_to_cloud_latency_report.md` (sensor-to-sidecar, 80s session budget, sync queue flush latency)
  - `docs/reports/measurable_requirements_verification.md` (audit table for all 6 requirements)
- [ ] Write unit test `tests/unit/test_evidence_generator.py` verifying report generation and non-empty markdown files.

### Task 5: Plain-English Module Guides & Comprehensive README
- [ ] Write `docs/modules/rppg_contactless_hr.md` (C6 theory, POS formula, lighting sensitivity, judge Q&A).
- [ ] Write `docs/modules/hardware_and_pi.md` (wiring table, pin mappings, low-voltage battery safety, judge Q&A).
- [ ] Update root `README.md` with system overview, architecture, 6-requirement verification table, dataset citations, and quickstart for Windows & Raspberry Pi 4.
- [ ] Update `docs/canonical_identifiers.md` with all M6 classes, functions, and CLI scripts.
- [ ] Update `C:\Users\SPEED\.gemini\antigravity\brain\224c352d-5a3e-47c5-ac60-ffc1cd29c9c0\task.md`.

### Task 6: Full Multi-Suite Verification
- [ ] Run full Python pytest suite (`pytest -m "not hardware" -v`).
- [ ] Run Ruff linter (`ruff check src tests scripts`).
- [ ] Run Firebase Cloud Functions tests (`npm test` in `firebase/functions`).
- [ ] Run Desktop test and build (`npx tsc --noEmit && npm test && npm run build:renderer` in `desktop/`).
- [ ] Deliver concise 3-bullet Milestone 6 completion summary.
