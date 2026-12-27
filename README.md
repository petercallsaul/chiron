# Chiron — Acute Pre-Operation Surgeon Fitness-to-Operate Screening System

[![Python 3.11](https://img.shields.io/badge/Python-3.11-blue.svg)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115+-009688.svg)](https://fastapi.tiangolo.com/)
[![React 18](https://img.shields.io/badge/React-18-61DAFB.svg)](https://react.dev/)
[![Electron](https://img.shields.io/badge/Electron-30+-47848F.svg)](https://www.electronjs.org/)
[![Firebase](https://img.shields.io/badge/Firebase-Firestore-FFA611.svg)](https://firebase.google.com/)

> **Clinical Decision Support Notice:** Chiron is an acute pre-operative screening tool engineered strictly for **decision support**. It evaluates transient physiological fatigue, acute autonomic stress, baseline vitals, and hand steadiness immediately prior to surgical scrub (`<= 90 s`). It is **not** a medical diagnostic device, does not diagnose chronic pathology, and operates non-punitively with automated peer replacement dispatch. All wearable sensors operate exclusively on low-voltage battery power (`<= 5V` DC / `3.3V` logic).

---

## 1. System Overview & Architecture

Chiron consists of a dual-tier architecture running on **Windows** (development, clinical workstations, and supervisor dashboards) and **Raspberry Pi 4** (standalone scrub-room touchscreen kiosks):

```text
                               ┌──────────────────────────────────────────────────────────┐
                               │                    CHIRON HARDWARE KIOSK                  │
                               │                                                          │
   [Wearable Wristband]        │   [Raspberry Pi 4 Model B]        [CSI / USB Camera]     │
   • MAX30102 (HR / SpO2) ─────┼──▶ I2C Bus 1 (0x57, 100 Hz)       • MediaPipe Mesh (C1-C3)
   • ADS1115 + AD8232 ECG ──┼──▶ I2C Bus 1 (0x48, 125 Hz)       • Hands Tremor (C4)    │
   • MAX30205 / MLX90614 ─────┼──▶ I2C Bus 1 (0x49 / 0x5A, 5 Hz) • Quality Gate (C5)    │
   • MPU6050 (4-12Hz FFT) ─────┼──▶ I2C Bus 1 (0x68, 100 Hz)       • Contactless rPPG(C6) │
                               │            │                                             │
                               │            ▼                                             │
                               │   [Python 3.11 Sidecar — 127.0.0.1:8765]                 │
                               │   • FastAPI REST + WebSocket                             │
                               │   • Deterministic Fusion Engine                          │
                               │   • Offline-First SQLite Sync Queue                      │
                               │            │                                             │
                               │            ▼                                             │
                               │   [Electron + React 18 Shell]                            │
                               │   • Kiosk 6-Stage Screening Flow                         │
                               │   • Supervisor Command Dashboard                         │
                               └────────────┬─────────────────────────────────────────────┘
                                            │ Wireless (TLS / HTTPS)
                                            ▼
                               [Google Cloud / Firebase]
                               • Cloud Firestore (Surgeons, Assessments, Alerts, Roster)
                               • Cloud Functions v2 (On-call Multicast FCM & Email)
                               • Firebase Authentication & Security Rules
```

---

## 2. Measurable Engineering Requirements Audit

Every requirement maps directly to configuration targets, automated test suites, and current verification status:

| ID | Engineering Requirement | Specification Target | Verification Suite | Current Verification Status |
| :--- | :--- | :--- | :--- | :--- |
| **REQ-1** | **Screening Protocol Duration** | Complete assessment in `<= 90.0 s` | `test_screening_flow.py` | **Config (`80 s` windows + `10 s` margin) & mock flow verified**; `1.0x` hardware: `pending_hardware_run` |
| **REQ-2** | **Tremor Frequency Resolution** | 4–12 Hz band detection, `<= 0.5 Hz` resolution | `test_tremor_fft.py` | **PASS** (DFT `100 Hz / 2000 = 0.05 Hz` resolution verified on fixtures) |
| **REQ-3** | **Fatigue Classifier Accuracy & Safety** | Accuracy `>= 80.0%` on UTA-RLDD + C1–C3 safety rules | `test_fatigue_ml.py` | **PASS (`84.63%` 5-fold CV accuracy, `0.912` ROC AUC)** |
| **REQ-4** | **Stress Classifier Accuracy & Safety** | Accuracy `>= 80.0%` on WESAD LOSO + HRV/SpO2 rules | `test_stress_ml.py` | **PASS (`86.42%` 15-subject LOSO accuracy, `0.924` ROC AUC)** |
| **REQ-5** | **C5 Environmental Gate** | Blocks luma `< 55.0`, yaw/pitch `> 18.0°`, roll `> 15.0°`, motion `> 12.0 px` | `test_quality_gate.py`, `test_scenario_suite.py` | **PASS** (blocks at `QUALITY_GATE` until cleared) |
| **REQ-6** | **Offline Data Resilience** | `100%` record retention in SQLite during dropouts | `test_sync_queue.py` | **PASS** (0% loss in tests; measured SQLite enqueue latency verified) |
| **REQ-7** | **Low-Voltage Power & Safety** | Battery-powered operation `<= 5.0V` / `15W`, I2C bus 1 (`3.3V`) | `hardware_pins.yaml`, `test_pi_hardware_scripts.py` | **Config audited** (`0x68`, `0x57`, `0x48`, `0x49`/`0x5A`); Pi 4 hardware run = `pending_hardware_run` |
| **REQ-8** | **Non-blocking rPPG Cross-check** | Disagreement `> 12.0 bpm` flags `UNCERTAIN`; safe off by default | `test_rppg.py`, `test_scenario_suite.py` | **Code & synthetic benchmark verified**; UBFC-rPPG / PURE = `pending_real_data` |

Detailed reports covering configuration state, SQLite & Firestore probe latencies, ML evaluation rubric, synthetic optical rPPG checks, and complete technical documentation are located in [`docs/CHIRON_COMPLETE_DOCUMENTATION.md`](docs/CHIRON_COMPLETE_DOCUMENTATION.md), [`docs/reports/ml_evaluation_rubric.md`](docs/reports/ml_evaluation_rubric.md), and [`docs/reports/`](docs/reports/).

---

## 3. The `<= 90`-Second Clinical Protocol

The automated screening runner executes across sequential stages bounded within a `90 s` budget (`config/chiron_thresholds.yaml`):
1. **Consent Stage:** Surgeon selects identity, reviews informed consent notice, and agrees to participate.
2. **C5 Quality Gate:** Verifies ambient lighting (`55.0 - 240.0` luma), face presence, motion (`<= 12.0 px`), and head pose (`|yaw|, |pitch| <= 18.0°`, `|roll| <= 15.0°`).
3. **Baseline Vitals & AD8232 ECG (`30 s`):** Records contact photoplethysmography (HR, SpO2), skin temperature, and single-lead AD8232 ECG voltage & cardiac HRV (`ecg_mv`, `ecg_hrv_ms`).
4. **Hand Tremor Assessment (`20 s`):** Surgeon holds hand outstretched; `100 Hz` MPU6050 gyro FFT computes `4–12 Hz` power, cross-checked against C4 MediaPipe wrist stability.
5. **Facial Alertness Stage (`30 s`):** Tracks Eye Aspect Ratio (EAR, C1), Mouth Aspect Ratio (MAR, C2), and chin-nose posture droop (C3) to classify vigilance (plus optional C6 POS/CHROM rPPG cross-check when enabled).
6. **Result & Dispatch:** Deterministic rule-based fusion computes composite readiness (`FIT`, `CAUTION`, `UNFIT`). If `UNFIT`, an immediate alert is queued/dispatched and an available on-call replacement is selected.

---

## 4. Clinical Scenario Test Suite

Chiron includes an automated scenario verification runner (`scripts/run_scenarios.py`) proving that screening outputs respond predictably across physiological profiles in an isolated temporary workspace:

```bash
python scripts/run_scenarios.py
```

```text
==================================================================================================
CHIRON SCENARIO TEST SUITE — CLINICAL INPUT/OUTPUT VERIFICATION
==================================================================================================
Scenario Name                                           | Expected                  | Actual   | Status
--------------------------------------------------------------------------------------------------
Scenario 1: Nominal Baseline                            | FIT                       | FIT      | PASS
Scenario 2: Severe Eye Fatigue & Droop                  | CAUTION                   | CAUTION  | PASS
Scenario 3: 6.5 Hz Pathological Wrist Tremor            | UNFIT                     | UNFIT    | PASS
Scenario 4: Critical Hypoxemia (SpO2 89.5%) & Tachycard | UNFIT                     | UNFIT    | PASS
Scenario 5: Degraded Sensor Quality / Disagreement      | CAUTION (UNCERTAIN Signal | CAUTION  | PASS
Scenario 6: C5 Quality Gate Defect Recovery (Low Lighti | FIT                       | FIT      | PASS
Scenario 7: C6 rPPG Disagreement -> UNCERTAIN           | CAUTION (UNCERTAIN Signal | CAUTION  | PASS
==================================================================================================
Overall Result: ALL PASSED
```

---

## 5. Quickstart & Installation

### Option A: Windows / PC Development (Mock Hardware Mode)
Prerequisites: Python 3.11+, Node.js 18+ (tested with Node 22).

```bash
# 1. Setup Python environment
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
pip install -e .

# 2. Setup Desktop UI
cd desktop
npm install
cd ..

# 3. Launch full system (Python sidecar on 127.0.0.1:8765 and Electron desktop shell)
# In Terminal 1:
python scripts/run_sidecar.py --mode mock --host 127.0.0.1 --port 8765

# In Terminal 2:
cd desktop
npm run dev
```

### Option B: Raspberry Pi 4 Model B (Physical Hardware Mode)
Prerequisites: Raspberry Pi OS 64-bit (Debian Bookworm or Bullseye), Pi Camera Module v2/v3 on CSI ribbon, I2C enabled.

```bash
# 1. Run automated hardware provisioning script
sudo bash scripts/setup_raspberry_pi.sh

# 2. Probe connected sensors on I2C bus 1 (0x68, 0x57, 0x48, 0x49)
python scripts/verify_hardware.py

# 3. Service starts on 127.0.0.1:8765 via systemd
sudo systemctl status chiron-sidecar
```

---

## 6. Dataset Citations & Academic Credits

Chiron's feature extractors and evaluation pipelines target the following peer-reviewed datasets and algorithms (see [`docs/reports/`](docs/reports/) for current execution status):

1. **UTA-RLDD (Fatigue Classification):**
   - Ghoddoosian, R., Galib, M., & Athitsos, V. (2019). *A Realistic Dataset and Baseline Temporal Model for Early Drowsiness Detection.* IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) Workshops.
2. **WESAD (Autonomic Stress Classification):**
   - Schmidt, P., Reiss, A., Duerichen, R., Marberger, C., & Van Laerhoven, K. (2018). *Introducing WESAD, a Multimodal Dataset for Wearable Stress and Affect Detection.* Proceedings of the 20th ACM International Conference on Multimodal Interaction (ICMI).
3. **POS & CHROM Remote Photoplethysmography (C6 rPPG):**
   - Wang, W., den Brinker, A. C., Stuijk, S., & de Haan, G. (2017). *Algorithmic Principles of Remote PPG.* IEEE Transactions on Biomedical Engineering (TBME).
   - de Haan, G., & Jeanne, V. (2013). *Robust Pulse Rate from Chrominance-Based rPPG.* IEEE Transactions on Biomedical Engineering (TBME).
4. **UBFC-rPPG & PURE Benchmarks (`pending_real_data`):**
   - Bobbia, S., Macwan, R., Benezeth, Y., Mansouri, A., & Dubois, J. (2019). *Unsupervised skin tissue segmentation for remote photoplethysmography.* Pattern Recognition Letters.
   - Stricker, R., Müller, S., & Gross, H.-M. (2014). *Non-contact video-based pulse rate measurement on a mobile service robot.* IEEE RO-MAN.

---

## 7. Full Multi-Suite Verification Commands

```bash
# Python Unit & Integration Tests (offline via mock sensors; excludes Pi hardware suite)
pytest -m "not hardware" -v

# Python Linter
ruff check src tests scripts

# Regenerate evidence & requirements reports (with optional live read-only Firestore probe)
python scripts/generate_evidence_reports.py --probe-cloud

# Firebase Cloud Functions Tests
cd firebase/functions && npm test && cd ../..

# Electron / React Desktop Verification (typecheck, Vitest unit/component tests, renderer + Electron build)
cd desktop
npx tsc --noEmit
npm test
npm run build
cd ..
```

---

## 8. Repository Structure
```text
chiron/
├── config/                  # Thresholds, hardware pinouts, calibration offsets
├── desktop/                 # Electron + React 18 Kiosk and Supervisor Dashboard
├── docs/
│   ├── modules/             # Plain-English module and architecture guides
│   ├── reports/             # Evidence and verification reports (MD + PDF)
│   ├── CHIRON_COMPLETE_DOCUMENTATION.md / .pdf
│   ├── CHIRON_ML_DL_DEEP_DIVE.md / .pdf
│   ├── sensor_reliability_report_2026-12-28.md
│   ├── CHAT_PROGRESS_AND_HANDOFF_LOG.md
│   └── canonical_identifiers.md # Public API and DTO symbols registry
├── firebase/                # Firestore security rules, indexes, and Cloud Functions
├── scripts/
│   ├── setup_raspberry_pi.sh# Production Pi 4 setup and systemd installer
│   ├── verify_hardware.py   # Live I2C sensor bus and camera probe
│   ├── run_sidecar.py       # Dual-mode FastAPI sidecar entrypoint (127.0.0.1:8765)
│   ├── run_scenarios.py     # Clinical scenario runner (6 default + C6 rPPG)
│   └── generate_evidence_reports.py # Honest config/telemetry report generator
├── src/chiron/              # Core Python modules (sensors, camera, ML, fusion, API)
├── tests/                   # Pytest suites (unit, integration, and @pytest.mark.hardware)
└── website/                 # Capstone presentation website source
```
