# AD8232 Single-Lead ECG Replacement, WESAD Chest-ECG Stress AI & Camera-First Popup Kiosk Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` to implement this plan task-by-task cleanly with TDD (`superpowers:test-driven-development`) and `superpowers:verification-before-completion`.

**Goal:**
1. Replace Grove GSR (`ADS1115_GSR`) completely across schemas, configs, I2C driver (`ADS1115ECGDriver`), mock/calibration/verification scripts, fusion, docs, Firestore rules (via `firestore-rules-author`), Desktop UI/UX, and WESAD Stress AI (`stress_pipeline.py`, `stress_inference.py`, `wesad_colab_trainer.ipynb`) with the **AD8232 Single-Lead ECG Module** (`DC 3.3V`, Analog Output, `36x31x18mm`, `-40°C..+85°C`).
2. Keep the **Optical Screening Feed** pinned at the top of `.workstation-left-col` in natural uncropped `4:3` / `16:10` aspect ratio, move Step 1 Check-In and Step 2 Consent into centered `role="dialog"` popup windows over a slim top `KioskCheckInStrip`, and preserve both existing side option lists untouched.
3. Run full test suites, live headless Electron screenshots (`1440x920`, `860x900`), perform a whole-project `code-reviewer` audit & fix cycle, rebuild the Windows release package, and provide a comprehensive Google Colab tutorial covering the updated WESAD + UTA-RLDD pipelines.

---

### Task 1: Backend Core Schemas, Configs, AD8232 Hardware Driver, Calibration & Mock Simulator (TDD)

**Files:**
- Modify tests first (RED): `tests/unit/test_core_schemas.py`, `tests/unit/test_config_loader.py`, `tests/unit/test_sensor_drivers.py`, `tests/unit/test_mock_sensors.py`, `tests/unit/test_calibration.py`, `tests/unit/test_pi_hardware_scripts.py`
- Modify/Create/Delete implementation (GREEN):
  - `src/chiron/core/schemas.py` (`SensorType.ADS1115_ECG`, `VitalsReading` with `ecg_mv` & `ecg_hrv_ms`)
  - `src/chiron/core/config_loader.py` (`SamplingRatesConfig.ecg`, `StressThresholdConfig.hrv_caution_ms` / `hrv_unfit_ms`, `ADS1115ECGPinConfig` / `DevicesPinConfig.ads1115_ecg`, `OffsetValues.ecg_mv_offset`)
  - `config/chiron_thresholds.yaml`, `config/hardware_pins.yaml`, `config/calibration_offsets.json`
  - Create `src/chiron/sensors/ads1115_ecg.py` (`ADS1115ECGDriver` converting 3.3V analog voltage relative to `midrail_v=1.65V` via `ad8232_gain_v_per_mv=0.0011` into `ecg_mv`, detecting rail saturation/leads-off `<=0.05V` or `>=3.25V`, estimating rolling HRV `ecg_hrv_ms`), delete `src/chiron/sensors/ads1115_gsr.py`
  - Update `src/chiron/sensors/manager.py`, `src/chiron/sensors/mock_sensors.py`, `src/chiron/sensors/calibration.py`, `scripts/calibrate_sensors.py`, `scripts/verify_hardware.py`

### Task 2: WESAD Chest-ECG Stress ML, Inference, Fusion, API, Docs & Firestore Rules (TDD)

**Files:**
- Modify tests first (RED): `tests/unit/test_stress_ml.py`, `tests/unit/test_fusion_engine.py`, `tests/integration/test_screening_flow.py`
- Modify implementation (GREEN):
  - `src/chiron/ml/stress_pipeline.py`: Replace `EDA` features with rate-invariant single-lead ECG R-peak & HRV features (`ecg_hr_bpm`, `ecg_hrv_sdnn_ms`, `ecg_hrv_rmssd_ms`, `ecg_pnn50_pct`, `ecg_lf_hf_ratio`, `ecg_rms_mv`) + BVP/IR, `skin_temp_c`, ACC (12 features); update `load_wesad_subject_features` to read `raw["signal"]["chest"]["ECG"]` (`700 Hz`) + `wrist` `BVP/TEMP/ACC`.
  - `src/chiron/ml/stress_inference.py`: HRV heuristic fallback (`hrv_caution_ms`, `hrv_unfit_ms`) + `predict_from_windows` / `predict_from_vitals`.
  - `src/chiron/fusion/fusion_engine.py`, `src/chiron/api/screening_runner.py`, `src/chiron/api/server.py` (telemetry `ecg_mv` / `ecg_hrv_ms` & synthetic ECG window generation).
  - `scripts/train_stress.py`, `notebooks/wesad_colab_trainer.ipynb`, `scripts/generate_evidence_reports.py`.
  - `docs/datasets/WESAD_README.md`, `docs/canonical_identifiers.md`, `docs/modules/*.md`, `README.md`.
  - **Firestore Rules:** Delegate `firebase/firestore.rules` (`gsr_us_offset` -> `ecg_mv_offset`) to **`firestore-rules-author`** subagent.
- Verify: `ruff check src tests scripts`, `pytest -m "not hardware" -v`, `python scripts/train_stress.py --smoke`, `python scripts/run_scenarios.py`, `cd firebase/functions && npm test`.

### Task 3: Desktop UI — AD8232 ECG Telemetry Card, Camera-First Pinning, Aspect Ratio & Step 1/2 Modals (TDD)

**Files:**
- Modify tests first (RED): `desktop/src/App.test.tsx`, `desktop/src/workstationUi.test.tsx`
- Modify implementation (GREEN):
  - `desktop/src/types/chiron.ts` (`ecg_mv`, `ecg_hrv_ms`)
  - `desktop/src/components/StatusShell.tsx` (verify dynamic `aspectRatio`, uncropped `object-fit: contain`)
  - `desktop/src/components/KioskViews.tsx` (`KioskCheckInStrip`, `KioskCheckInModal`, `KioskConsentView` dialog wrapper + AD8232 copy, `BaselineVitalsView` ECG copy, `LiveBiometricSidebar` with **ECG · AD8232** KPI card and exact preserved `Optical CV & Inference` list)
  - `desktop/src/App.tsx` (preserve `.desktop-sidebar` options verbatim, `history.ecg`, `checkInModalOpen` + Escape/stepper wiring, pinned `<CameraViewport />` first in `.workstation-left-col`)
  - `desktop/src/styles/theme.css` (`.checkin-strip`, kiosk modal styles, `.camera-viewport` `width: min(100%, 560px); max-height: 400px; aspect-ratio: 4 / 3;`, `object-fit: contain`)
- Verify: `cd desktop && npm run build && npm test`.

### Task 4: Live Electron Verification, Whole-Project Review & Windows Release Build

- Capture live Electron screenshots (`1440x920`, `860x900`) covering Idle (camera first + uncropped aspect), Step 1 Check-In popup, Step 2 Consent popup, Active Baseline capture, Result, Dashboard, and CloudModal; visually inspect via `read_file`.
- Run repo-wide GSR/EDA audit (`rg`) and spawn fresh **`code-reviewer`** subagent across the full workspace to review & catch any regressions or dead code; fix any findings via TDD and re-run all test suites.
- Rebuild Windows sidecar (`scripts/build_sidecar.py`) + Electron package (`npm run package:win`), verify `WESAD.zip` integrity & zero secrets in release resources, and write the comprehensive Google Colab tutorial for the user.
