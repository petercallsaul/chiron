# Chiron Rebrand, Capstone Evidence Sync & Comprehensive Documentation Plan

**Goal:** Rebrand the entire pre-operative surgical readiness system from Chiron to **Chiron** across Python, Electron/React, Firebase, scripts, configs, and documentation; align hardware verification with wired Pi sensors (`MLX90614 0x5A`, `AD8232 LO+/LO-`); close Capstone Challenge 2026–2027 evidence/rubric gaps; author complete technical documentation; and rebuild all deliverables.

**Architecture:** Preserve deterministic clinical safety thresholds, existing trained ML artifacts (`fatigue_model.joblib`, `stress_model.joblib`), and Firebase project credentials while cleanly renaming packages (`src/chiron`), configuration (`config/chiron_thresholds.yaml`), sidecar (`chiron-sidecar.exe`), and desktop executable (`Chiron Pre-Op Screening.exe`).

**Tech Stack:** Python 3.11 (FastAPI, Pydantic, scikit-learn, SciPy, MediaPipe, OpenCV), TypeScript/React 18 + Electron 33 + Vite, Firebase Firestore & Cloud Functions v2, Raspberry Pi 4 I2C/CSI hardware.

---

## Execution Checklist

1. **Task 1: Python Package & Core Config Rebrand (`src/chiron`, `chiron_thresholds.yaml`)**
   - Rename `src/chiron` -> `src/chiron` and `config/chiron_thresholds.yaml` -> `config/chiron_thresholds.yaml`.
   - Update `ChironThresholdsConfig`, `CHIRON_*` environment variables (with silent legacy fallback where helpful), `pyproject.toml`, `.env.example`, `.env`, `scripts/`, `tests/`, and `pi_sensors_dash.py`.
2. **Task 2: Hardware Pinout & Verification Alignment**
   - Update `config/hardware_pins.yaml` and `scripts/verify_hardware.py` so skin temperature verification recognizes both `MLX90614 (0x5A)` and `MAX30205 (0x49)`, and documents AD8232 `LO+` (GPIO 17) / `LO-` (GPIO 27).
   - Update and verify `tests/unit/test_pi_hardware_scripts.py` and `tests/unit/test_config_loader.py`.
3. **Task 3: Capstone Challenge Evidence Sync & ML/DL Rubric**
   - Update `scripts/generate_evidence_reports.py` to parse both `fatigue_model_report.md` (`84.63%`) and `stress_model_report.md` (`86.42%`) and reflect deterministic clinical safety overrides alongside `>= 80%` AI accuracy.
   - Author `docs/reports/ml_evaluation_rubric.md` for exhibition grading.
   - Re-run `scripts/generate_evidence_reports.py` and update `README.md`.
4. **Task 4: Desktop UI, Electron, Firebase & Icon Rebrand**
   - Update `scripts/generate_app_icon.py` to High-Craft Titanium Slate + Surgical Teal palette and generate `chiron-icon.png`, `icon.png`, `icon.ico`.
   - Rename `desktop/src/types/chiron.ts` -> `chiron.ts` and update Electron (`main.ts`, `preload.ts`, `sidecar.ts`), `package.json`, `index.html`, React components, tests, and Firebase Functions (`onChironUnfitAlertCreated`, `CHIRON ALERT`).
   - Update `scripts/build_sidecar.py`, `scripts/setup_raspberry_pi.sh`, `scripts/launch_kiosk.sh`.
5. **Task 5: Comprehensive Documentation Suite**
   - Rebrand `docs/canonical_identifiers.md`, `docs/datasets/*.md`, `docs/modules/*.md`, and `docs/reports/*`.
   - Author `docs/CHIRON_COMPLETE_DOCUMENTATION.md` covering architecture, wiring, math/DSP, ML/CV, fusion policy, API/cloud security, testing, and exhibition runbook.
6. **Task 6: Multi-Suite Verification & Final Packaging**
   - Reinstall editable `chiron` package, run `ruff`, `pytest -m "not hardware"`, `run_scenarios.py`, `firebase/functions` tests, `vitest`, `tsc`, `vite build`.
   - Rebuild `dist-sidecar/chiron-sidecar/chiron-sidecar.exe` and `desktop/release/win-unpacked/Chiron Pre-Op Screening.exe`.
