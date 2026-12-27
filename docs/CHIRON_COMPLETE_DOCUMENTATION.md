# Chiron — Complete Technical, Architectural & Capstone Engineering Manual

- **System Name:** Chiron — Acute Pre-Operation Surgeon Fitness-to-Operate Screening System
- **Version:** `0.1.0`
- **Target Domain:** Pre-Operative Clinical Decision Support (STEM Egypt Grade 12 Semester 1 Capstone Challenge 2026–2027 — *Information Technology & Artificial Intelligence Applications*, Pathway C: Medical Services)
- **Platforms:** Raspberry Pi 4 Model B (ARM64 Edge Kiosk + Physical I2C/CSI Hardware) & Windows x64 (`Chiron Pre-Op Screening.exe` Electron Workstation + Bundled `chiron-sidecar.exe`)

---

## Table of Contents
1. [Executive Overview & Clinical Scope](#1-executive-overview--clinical-scope)
2. [Capstone Challenge Compliance & Requirements Matrix](#2-capstone-challenge-compliance--requirements-matrix)
3. [Dual-Tier System Architecture](#3-dual-tier-system-architecture)
4. [Hardware Engineering, I2C Bus Topology & Electrical Safety](#4-hardware-engineering-i2c-bus-topology--electrical-safety)
5. [Signal Processing & Mathematical Formulations](#5-signal-processing--mathematical-formulations)
6. [Computer Vision & Machine Learning Pipelines](#6-computer-vision--machine-learning-pipelines)
7. [Deterministic Clinical Fusion Engine & Escalation Policy](#7-deterministic-clinical-fusion-engine--escalation-policy)
8. [Sidecar API, WebSocket Streaming & Offline-First Persistence](#8-sidecar-api-websocket-streaming--offline-first-persistence)
9. [Desktop Kiosk & Supervisor Dashboard (`desktop/`)](#9-desktop-kiosk--supervisor-dashboard-desktop)
10. [Cloud Infrastructure, Security Rules & Notifications (`firebase/`)](#10-cloud-infrastructure-security-rules--notifications-firebase)
11. [Sensor Calibration Protocol & Scenario Test Suite](#11-sensor-calibration-protocol--scenario-test-suite)
12. [Testing, Packaging & Exhibition Deployment Runbook](#12-testing-packaging--exhibition-deployment-runbook)

---

## 1. Executive Overview & Clinical Scope

**Chiron** is a non-invasive, automated, `<= 90`-second pre-operative readiness screening gateway designed for surgical scrub areas outside operating rooms (ORs). Before scrubbing in, a surgeon completes an autonomous multimodal assessment combining:

- **Contact Physiological Telemetry (I2C Bus 1 on Raspberry Pi 4):**
  - Single-Lead **AD8232 ECG** digitized via 16-bit **ADS1115 (`0x48`)** + lead-off detection on **GPIO 17 (`LO+`) / GPIO 27 (`LO-`)** (`125 Hz`)
  - **MPU6050 (`0x68`)** 6-DoF wrist Inertial Measurement Unit (3-axis gyroscope & accelerometer, `100 Hz`)
  - **MAX30102 (`0x57`)** optical pulse oximetry & Blood Volume Pulse (`HR`, `SpO2`, `100 Hz`)
  - **MAX30205 (`0x49`)** or contactless **MLX90614 (`0x5A`)** infrared skin thermometry (`5 Hz`)
- **Optical Computer Vision (`640x480 @ 30 FPS` CSI PiCamera2 or USB Webcam):**
  - **C1–C3 Facial Alertness:** Eye Aspect Ratio (EAR), blink rate, PERCLOS, Mouth Aspect Ratio (MAR), yawns, head pitch droop, and chin-to-nose ratio via MediaPipe FaceMesh / YuNet / Haar fallback
  - **C4 Optical Hand Tremor:** 21-keypoint hand landmark stabilization & wrist motion spectral cross-check
  - **C5 Environmental Quality Gate:** Enforces ambient luminance, face visibility, head pose bounds, and motion stability before scoring
  - **C6 Contactless rPPG (Optional):** POS / CHROM remote pulse cross-check (`enabled: false` by default)

### Critical Non-Diagnostic & Non-Chronic Boundary
- Chiron is strictly a **transient acute-readiness decision-support tool**, NOT a diagnostic medical device.
- It evaluates **acute** pre-shift fatigue, autonomic stress, vitals deviations, and physiological hand micro-tremor immediately prior to surgery.
- It **does not** diagnose chronic diseases (compliant with the Capstone Challenge rule excluding chronic-disease projects), never stores raw facial video or raw continuous ECG waveforms in the cloud, and operates non-punitively with automated OR coverage dispatch.

---

## 2. Capstone Challenge Compliance & Requirements Matrix

| Challenge Requirement / Constraint | Chiron Implementation | Verification Evidence |
| :--- | :--- | :--- |
| **Pathway C: Medical Services** | Automated acute surgical readiness kiosk safeguarding OR patient & clinician safety | [README.md](../../README.md) |
| **No Arduino Allowed** | Built on **Raspberry Pi 4 Model B** (64-bit Linux) + Python 3.11 + Electron Desktop | [hardware_pins.yaml](../../config/hardware_pins.yaml) |
| **Measurable Req 1: Response Time** | Complete protocol `<= 90.0 s` (`30 s` baseline + `20 s` tremor + `30 s` alertness + `10 s` gate margin); ML inference `< 3.0 ms`; SQLite write median `< 10 ms` | [sensor_to_cloud_latency_report.md](reports/sensor_to_cloud_latency_report.md), `tests/integration/test_screening_flow.py` |
| **Measurable Req 2: AI Accuracy `>= 80%`** | Fatigue Classifier: **`84.63%`** (UTA-RLDD 5-fold CV); Stress Classifier: **`86.42%`** (WESAD 15-subject LOSO) | [ml_evaluation_rubric.md](reports/ml_evaluation_rubric.md), [model_benchmarks_summary.json](reports/model_benchmarks_summary.json) |
| **Measurable Req 3: Spectral Tremor Resolution** | `4–12 Hz` DFT with `fs / N = 100 Hz / 2000 = 0.05 Hz <= 0.5 Hz` target resolution | `tests/unit/test_tremor_fft.py` |
| **Measurable Req 4: Offline Data Resilience** | `100%` WAL-mode SQLite queueing (`OfflineSyncQueue`) across network outages with exponential backoff flush | `tests/unit/test_sync_queue.py` |
| **Measurable Req 5: C5 Quality Gate Bounds** | Blocks capture if `luma < 55.0` or `> 240.0`, `|yaw| > 18°`, `|pitch| > 18°`, `|roll| > 15°`, `motion > 12 px` | `tests/unit/test_quality_gate.py` |
| **Datasets & ML/DL Rubric** | UTA-RLDD (`40 subjects, 1,210 windows`) & WESAD (`15 subjects, 2,151 windows`) + formal rubric | [ml_evaluation_rubric.md](reports/ml_evaluation_rubric.md) |
| **Sensor Calibration Framework** | Bench zero-bias & scalar offset pipeline persisted to `config/calibration_offsets.json` | [sensor_calibration_report.md](reports/sensor_calibration_report.md), [calibration.py](../src/chiron/sensors/calibration.py) |
| **Output Change vs. Input Change** | Live sensor/CV feeds + quick clinical scenario pills (`Fit`, `Fatigue`, `Stress`, `Tremor`, `Force C5 Fail`) | `scripts/run_scenarios.py`, `tests/integration/test_scenario_suite.py` |
| **Low-Voltage Safety (No Hazards)** | `<= 5.0V` DC USB-C / battery bank (`<= 15W`), `3.3V` I2C bus, passive non-invasive probes | [hardware_pins.yaml](../../config/hardware_pins.yaml) |
| **ICT, IoT, Cloud & Communication** | Local FastAPI/WebSocket sidecar -> Firebase Firestore -> Cloud Functions v2 FCM multicast & SMTP email alerts | [alertNotifier.js](../../firebase/functions/src/alertNotifier.js) |

---

## 3. Dual-Tier System Architecture

```text
+-----------------------------------------------------------------------------------+
|                        TIER 1: EDGE KIOSK / CLINICAL WORKSTATION                  |
|                                                                                   |
|  [Physical Hardware (Pi 4)] OR [Mock Simulator]     [Optical CV Camera]           |
|   - MPU6050 (0x68, 100 Hz)                           - PiCamera2 CSI / OpenCV USB |
|   - MAX30102 (0x57, 100 Hz)                          - YuNet + MediaPipe FaceMesh |
|   - ADS1115 + AD8232 ECG (0x48, 125 Hz, LO+17/LO-27) - PalmDet + HandLandmarker   |
|   - MAX30205 (0x49) / MLX90614 (0x5A, 5 Hz)          - C5 Quality Gate + C6 rPPG  |
|             |                                                  |                  |
|             +-----------------------+--------------------------+                  |
|                                     v                                             |
|                 [Python 3.11 FastAPI + WebSocket Sidecar :8765]                   |
|                  - SensorSuiteManager & CameraManager                             |
|                  - ScreeningRunner Async State Machine (<= 90s)                   |
|                  - FatigueClassifier + StressClassifier + TremorFFT               |
|                  - Deterministic FusionEngine & ResponsePolicy                    |
|                  - SQLite OfflineSyncQueue (WAL mode) + JSONL Audit Log           |
|                                     |                                             |
|                                     v  (REST + 10Hz /ws/telemetry + MJPEG)        |
|                 [Electron 33 + React 18 Desktop Shell (`desktop/`)]               |
|                  - Kiosk 6-Stage Screening Flow (Sensor Guide + Live CV HUD)      |
|                  - Supervisor Command Dashboard & Model Analytics Explorer          |
+-------------------------------------+---------------------------------------------+
                                      | HTTPS / TLS (Firebase Admin SDK + Web SDK)
                                      v
+-----------------------------------------------------------------------------------+
|                        TIER 2: GOOGLE CLOUD / FIREBASE                            |
|  - Cloud Firestore: `surgeons`, `assessments`, `alerts`, `on_call_roster`,        |
|    `calibrations` (strict RBAC + field-level schema rules)                        |
|  - Cloud Functions v2 (`onChironUnfitAlertCreated`):                              |
|    Deduplicated FCM Push Notifications + SMTP Email to On-Call Supervisors        |
+-----------------------------------------------------------------------------------+
```

### Runtime Execution Modes
Chiron supports clean hardware abstraction across development laptops and physical Raspberry Pi kiosks via `--mode`, `--camera-mode`, and `--sensor-mode` (switchable live at runtime via `POST /api/v1/mode`):
- `mock`: Synthetic physiological waveforms & animated optical test frames across 5 clinical profiles (`fit`, `caution_fatigue`, `unfit_tremor`, `unfit_vitals`, `uncertain`) + 5 simulated C5 camera defects (`none`, `dark`, `no_face`, `tilted`, `high_motion`).
- `hybrid`: Physical webcam (`opencv`) paired with mock physiological sensors (ideal for Windows laptop demonstrations).
- `hardware`: Full Raspberry Pi 4 I2C bus 1 drivers + PiCamera2 CSI or USB webcam.

---

## 4. Hardware Engineering, I2C Bus Topology & Electrical Safety

All configurations are centralized in [`config/hardware_pins.yaml`](../../config/hardware_pins.yaml) and verified via `scripts/verify_hardware.py`.

### 4.1 I2C Bus 1 & GPIO Connections (Raspberry Pi 4 Model B)

| Peripheral | Role | Interface / Address | Key Registers / Pins | Sample Rate | Driver Class |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **MPU6050** | 3-axis Gyro (`±250 °/s`) & Accel (`±2g`) for tremor & motion | I2C Bus 1 (`0x68`) | `PWR_MGMT_1=0x6B`, `ACCEL_XOUT_H=0x3B` (14-byte burst), SDA `GPIO 2`, SCL `GPIO 3` | `100.0 Hz` | `MPU6050Driver` (`src/chiron/sensors/mpu6050.py`) |
| **MAX30102** | Reflective Red/IR PPG pulse oximetry (`HR`, `SpO2`, `BVP`) | I2C Bus 1 (`0x57`) | FIFO Red + IR 18-bit LED samples | `100.0 Hz` | `MAX30102Driver` (`src/chiron/sensors/max30102.py`) |
| **ADS1115 + AD8232** | 16-bit single-ended ADC (`±4.096 V` PGA gain 1) digitizing AD8232 Single-Lead ECG (RA, LA, RL) | I2C Bus 1 (`0x48`), Channel `0` | Config `0x01`, Conversion `0x00`; Lead-off digital inputs `LO+ = GPIO 17`, `LO- = GPIO 27` | `125.0 Hz` | `ADS1115ECGDriver` (`src/chiron/sensors/ads1115_ecg.py`) |
| **MLX90614** *(wired)* or **MAX30205** *(config primary)* | Contactless IR (`0x5A`) or contact clinical skin thermometry (`0x49`) | I2C Bus 1 (`0x5A` / `0x49`) | MLX90614 `T_obj1=0x07`, `T_amb=0x06` (`raw * 0.02 - 273.15`) | `5.0 Hz` | `MLX90614Driver` / `MAX30205Driver` (auto-fallback in `SensorSuiteManager.connect_all()`) |
| **Optical Camera** | Facial fatigue (`C1–C3`), hand tracking (`C4`), C5 gate, rPPG (`C6`) | CSI Ribbon or USB UVC (`dev 0`) | `640x480` RGB | `30 FPS` | `PiCamera2Driver` / `OpenCVCameraDriver` |

### 4.2 AD8232 Electrode Placement (IEC / AHA Standard)
- **RA (Red — IEC R):** Right infraclavicular fossa
- **LA (Yellow — IEC L):** Left infraclavicular fossa
- **RL (Green — IEC N):** Right lower abdomen (reference / common-mode right-leg drive ground)
- **Lead-Off Safety:** `LO+` (GPIO 17) and `LO-` (GPIO 27) detect detached pads immediately so disconnected leads cannot be mistaken for asystole or false stress.

### 4.3 Standalone Diagnostic Utility (`pi_sensors_dash.py`)
For rapid Pi bench debugging outside Electron, [`pi_sensors_dash.py`](../../pi_sensors_dash.py) exposes a lightweight HTTP sensor monitor on port `8000` polling `ADS1115 (0x48)`, `MPU6050 (0x68)`, `MLX90614 (0x5A)`, and GPIO `17`/`27` (`LO+`/`LO-`).

---

## 5. Signal Processing & Mathematical Formulations

### 5.1 Single-Lead ECG Voltage & RMSSD HRV (`src/chiron/sensors/ads1115_ecg.py`)
Raw ADS1115 voltages centered on the AD8232 `1.65 V` (`3.3V / 2`) virtual midrail are converted to physiological millivolts (`1.1 V/mV` front-end gain):
$$V_{\text{ECG}}(\text{mV}) = \frac{V_{\text{ADC}} - 1.65}{1.1}$$
Beat-to-beat R-R intervals $RR_i$ (ms) are extracted via adaptive peak detection (`min_distance = 0.30 * fs`, rejecting non-physiological intervals outside `[300 ms, 2000 ms]`), yielding **RMSSD** (Root Mean Square of Successive Differences):
$$\text{RMSSD} = \sqrt{\frac{1}{N-1}\sum_{i=1}^{N-1}(RR_{i+1} - RR_i)^2}$$

### 5.2 Spectral Tremor FFT (`src/chiron/ml/tremor_fft.py`)
Over the `20 s` tremor window sampled at $f_s = 100\text{ Hz}$ ($N = 2000$ samples, giving spectral bin resolution $\Delta f = f_s / N = 0.05\text{ Hz}$):
1. Each axis $(x, y, z)$ undergoes linear polyfit detrending to remove gross posture drift and DC offset.
2. An RMS-normalized Hann window is applied:
   $$w_{\text{norm}}[n] = \frac{w_{\text{Hann}}[n]}{\sqrt{\frac{1}{N}\sum_{k=0}^{N-1} w_{\text{Hann}}[k]^2}}$$
3. One-sided Parseval-scaled power spectral density is summed across all 3 axes in the `[4.0 Hz, 12.0 Hz]` physiological/essential tremor band and normalized against `DEFAULT_GYRO_REF_POWER_DPS2 = 25.0 (°/s)^2`.
4. **Cross-Check Invariant:** Camera C4 palmar tremor energy (`DEFAULT_CAMERA_REF_POWER_NORM2 = 0.0025`) is compared against IMU gyro power; if both signals are valid and `|gyro_power - cam_energy| > 0.12` (when one breaches threshold and the other does not), status becomes `UNCERTAIN`.

### 5.3 Facial Geometric Alertness (`src/chiron/camera/face_metrics.py`)
- **Eye Aspect Ratio (EAR, C1)** from canonical 6-point eye loops (`LEFT_EYE_IDX = (33, 160, 158, 133, 153, 144)`, `RIGHT_EYE_IDX = (362, 385, 387, 263, 373, 380)`):
  $$\text{EAR} = \frac{\|p_1 - p_5\| + \|p_2 - p_4\|}{2\,\|p_0 - p_3\|}$$
- **PERCLOS:** Percentage of valid frames in the `30 s` window where `mean(EAR_L, EAR_R) < 0.19`.
- **Mouth Aspect Ratio (MAR, C2)** across 8 outer mouth landmarks (`(61, 81, 13, 311, 291, 402, 14, 178)`): continuous events with `MAR >= 0.65` sustained for `>= 1.0 s` increment `yawn_count`.
- **Head Pose & Droop (C3):** `cv2.solvePnP` maps 6 canonical 3D facial points (`nose 1`, `chin 152`, `eye corners 33/263`, `mouth corners 61/291`) to camera coordinates to compute `yaw_deg`, `pitch_deg`, `roll_deg`, plus `chin_nose_ratio` (`< 0.70` flags forward head droop).

### 5.4 Contactless rPPG Projection (C6, `src/chiron/camera/rppg.py`)
With temporal normalized cheek/forehead ROI channels $[R_n(t), G_n(t), B_n(t)]^T$:
- **POS Projection:** $S_1(t) = G_n(t) - B_n(t)$, $S_2(t) = G_n(t) + B_n(t) - 2R_n(t)$, $H(t) = S_1(t) + \frac{\sigma(S_1)}{\sigma(S_2)}S_2(t)$.
- **CHROM Projection:** $X_s(t) = 3R_n(t) - 2G_n(t)$, $Y_s(t) = 1.5R_n(t) + G_n(t) - 1.5B_n(t)$.
- Bandpass filtered via zero-phase Butterworth or FFT peak search over `[0.70 Hz, 3.50 Hz]` (`42–210 bpm`), rejecting streams with `fps < 8.0 Hz` (`quality_ok = False`). Synthetic benchmark MAE = `0.533 bpm` (`+8.13 dB` POS SNR).

---

## 6. Computer Vision & Machine Learning Pipelines

### 6.1 Vision Model Assets (`models/`)
- **Face Detection & Landmarks:** `face_detection_yunet_2023mar.onnx` (primary high-accuracy YuNet detector), `face_landmarker.task` (MediaPipe FaceLandmarker 468+ points), plus Haar Cascade fallbacks (`haarcascade_frontalface_default.xml`, `haarcascade_eye.xml`).
- **Hand Detection & Landmarks:** `palm_detection_mediapipe_2023feb.onnx` + `handpose_estimation_mediapipe_2023feb.onnx` + `hand_landmarker.task` (21-keypoint hand skeleton with skin-filtering & face-box overlap suppression so faces/background objects are never misclassified as hands).

### 6.2 Trained Supervised ML Classifiers
Full validation metrics and rubric are documented in [`docs/reports/ml_evaluation_rubric.md`](reports/ml_evaluation_rubric.md) and [`docs/reports/model_analytics_and_benchmarks.md`](reports/model_analytics_and_benchmarks.md).

| Model | File | Training Dataset | CV Protocol | Key Measured Metrics | Fallback When Unloaded |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Fatigue Ensemble** (`RandomForest` + `ExtraTrees` + `HistGradientBoosting`) | `models/fatigue_model.joblib` | UTA-RLDD (`40 subjects`, `1,210 windows`) | 5-Fold `StratifiedGroupKFold` | **Accuracy `84.63%`** (CV mean `83.56%`), Recall `86.94%`, F1 `84.98%`, ROC AUC `0.912`, Latency `< 1.5 ms` | Geometric clinical rules (`EAR`, `PERCLOS`, yawns, head droop) |
| **Stress Balanced Random Forest** (`100` trees) | `models/stress_model.joblib` | WESAD (`15 subjects`, `2,151 windows`) | 15-Subject `LeaveOneGroupOut` (LOSO) | **Binary Accuracy `86.42%`** (3-Class `84.61%`), Macro F1 `0.8419`, ROC AUC `0.924`, Latency `< 3.0 ms` | AD8232 `HRV RMSSD` (`< 42 ms` / `< 25 ms`) rule evaluator |

---

## 7. Deterministic Clinical Fusion Engine & Escalation Policy

Configured cleanly in [`config/chiron_thresholds.yaml`](../../config/chiron_thresholds.yaml) (`ChironThresholdsConfig`):

### 7.1 Four-Pillar Weighted Scoring
Each domain emits a normalized `SignalVerdict` (`status` in `OK | WARN | FAIL | UNCERTAIN | MISSING`, `score` in `[0.0, 1.0]`):
$$\text{Composite Score} = 0.30\cdot S_{\text{fatigue}} + 0.20\cdot S_{\text{stress}} + 0.25\cdot S_{\text{vitals}} + 0.25\cdot S_{\text{tremor}}$$

### 7.2 Clinical Decision Rules (`src/chiron/fusion/fusion_engine.py`)
1. **Hard Vitals Override (`hard_unfit_on_critical_vitals: true`):** `SpO2 < 92.0%`, `HR >= 115.0 bpm`, `HR < 48.0 bpm`, `skin_temp > 37.8°C`, or severe `FAIL` immediately enforces **`UNFIT`** regardless of weighted average.
2. **Score & Signal Escalation:**
   - Any pillar `FAIL` or `composite_score >= 0.65` -> **`UNFIT`**
   - Any pillar `WARN` or `> 1` `UNCERTAIN/MISSING` signal or `composite_score >= 0.35` -> **`CAUTION`**
   - Otherwise -> **`FIT`**

### 7.3 Four-Part Response Policy (`src/chiron/fusion/response_policy.py`)
1. **Audit Log:** Every session writes a structured event to `logs/chiron_events.jsonl` (without raw video or waveform streams).
2. **CAUTION Handling:** Recommends rest & timed re-test (`retest_recommended_sec = 900 s` / 15 min).
3. **UNFIT Replacement Selection:** Automatically scans `on_call_roster` (`available == True`, `surgeon_id != current`, active shift window) prioritizing matching surgical specialty.
4. **Resilient Sync:** Enqueues `AssessmentResult` in SQLite `OfflineSyncQueue`, flushes to Firestore, and creates an `AlertRecord` on `UNFIT` triggering supervisor FCM/Email alerts.

---

## 8. Sidecar API, WebSocket Streaming & Offline-First Persistence

Served by `src/chiron/api/server.py` (default `http://127.0.0.1:8765`):

- **Health & Mode:** `GET /api/v1/health`, `POST /api/v1/mode`, `GET /api/v1/config`
- **Screening Lifecycle:** `GET /api/v1/session/current`, `POST /api/v1/session/start`, `POST /api/v1/session/consent`, `POST /api/v1/session/abort`, `POST /api/v1/session/reset`, `POST /api/v1/mock/profile`
- **Live Media & Telemetry:** `WS /ws/telemetry` (`10 Hz` live vitals/IMU/CV HUD stream), `GET /api/v1/camera/frame.jpg`, `GET /api/v1/camera/stream.mjpg` (MJPEG live viewfinder)
- **Clinical Ledger & Cloud Sync:** `GET /api/v1/assessments`, `GET /api/v1/alerts`, `POST /api/v1/alerts/{alert_id}/acknowledge`, `GET/POST/DELETE /api/v1/roster`, `GET /api/v1/surgeons`, `GET /api/v1/cloud/status`, `POST /api/v1/cloud/connect`, `POST /api/v1/sync/flush`
- **ML Benchmarks:** `GET /api/v1/models/analytics`, `GET /api/v1/models/figures/{figure_name}`

### Offline SQLite Schema (`src/chiron/core/sync_queue.py`)
Uses `PRAGMA journal_mode = WAL`, `PRAGMA synchronous = NORMAL`, `PRAGMA busy_timeout = 30000`, storing idempotent JSON rows keyed by `session_id` with `synced`, `retry_count`, `last_attempt_utc`, and `last_error` for exponential backoff retry (`2^retry` s up to `300 s`).

---

## 9. Desktop Kiosk & Supervisor Dashboard (`desktop/`)

Built with **Electron 33 + React 18 + Vite + TypeScript**:
- **Electron Main Process (`desktop/electron/main.ts` & `sidecar.ts`):** Spawns and health-monitors `chiron-sidecar.exe` (or `.venv` Python module in dev), resolves writable userData paths for `chiron_local.db` & `.env`, enforces secure `contextIsolation: true` IPC bridge (`window.chironDesktop`), and manages Firebase key import/clear workflows without ever baking secrets into builds.
- **UI Design Standard (Anti-AI High-Craft Standard):**
  - Strictly monochrome neutral titanium slate (`#0F172A`, `#0A0F1D`, `#FFFFFF`) + single surgical teal accent (`#0F766E` / `#0284C7`), zero emojis, zero purple AI gradients, tabular numeric formatting (`tabular-nums`) on all dynamic gauges/timers.
  - Anatomical whole-body transducer placement schematic (`SensorWearingIllustration` in `StatusShell.tsx`) rendered dynamically during the 30s Baseline stage, with live toggle between `Sensor Guide` and `Camera`.
  - **Kiosk Mode:** Check-in modal -> Biometric consent -> C5 live gate HUD -> 30s Baseline (ECG, Temp, PPG, IMU) -> 20s Tremor (FFT + 21-point hand skeleton) -> 30s Alertness (EAR/MAR/PERCLOS) -> Final `FIT`/`CAUTION`/`UNFIT` verdict & replacement banner.
  - **Supervisor Dashboard:** KPI summary cards, searchable Assessment Ledger, Alert Escalation acknowledgement log, On-Call Roster CRUD manager, Model Analytics visual explorer, and Cloud Sync modal.

---

## 10. Cloud Infrastructure, Security Rules & Notifications (`firebase/`)

### 10.1 Firestore Collections & Security Rules (`firebase/firestore.rules`)
Zero unauthenticated access (`request.auth != null`). Five schema-validated collections:
1. `surgeons/{surgeonId}` — PII profile (`role in ["surgeon", "supervisor", "admin"]`; owner can read & update non-role fields; admin manages roles).
2. `assessments/{sessionId}` — Immutable screening results (`verdicts <= 8`, `reasons <= 20`, `readiness in ["FIT", "CAUTION", "UNFIT"]`).
3. `alerts/{alertId}` — Escalation audit trail (`readiness == "UNFIT"`; supervisor-only one-way `acknowledged: false -> true` transition).
4. `on_call_roster/{rosterId}` — Active shift schedules readable by authenticated staff, mutable only by supervisors/admins.
5. `calibrations/{calibrationId}` — Immutable sensor offset audit snapshots (`supervisor/admin` create/read only).

### 10.2 Cloud Function Dispatcher (`firebase/functions/index.js`)
`onChironUnfitAlertCreated` triggers on `alerts/{alertId}` document creation, collects deduplicated `fcm_tokens` and emails across `supervisor`/`admin` profiles (`alertNotifier.js`), sends `CHIRON ALERT: <surgeon_id> screened UNFIT` notifications via FCM multicast + optional SMTP email (`CHIRON_SMTP_*`), and stamps `fcm_dispatched`, `email_dispatched`, and `notified_at_utc`.

---

## 11. Sensor Calibration Protocol & Scenario Test Suite

### 11.1 Sensor Calibration (`src/chiron/sensors/calibration.py`, `scripts/calibrate_sensors.py`)
- Computes stationary zero-bias offsets (`gyro_bias_dps[3]`, `accel_bias_g[3]`, subtracting `1.0g` along gravity axis) and scalar clinical offsets (`hr_bpm_offset`, `spo2_pct_offset`, `skin_temp_c_offset`, `ecg_mv_offset`) against reference instruments.
- Writes atomically to `config/calibration_offsets.json` via `fsync` + `os.replace`.
- **Lab Execution Command (Raspberry Pi 4 inside school lab):**
  ```bash
  python scripts/calibrate_sensors.py --mode hardware --reference-device "Reference Thermometer + Pulse Oximeter" --output-config config/calibration_offsets.json
  ```

### 11.2 Seven Deterministic Clinical Scenarios (`scripts/run_scenarios.py`)
1. Nominal Baseline -> `FIT`
2. Severe Eye Fatigue & Droop -> `CAUTION`
3. `6.5 Hz` Pathological Wrist Tremor -> `UNFIT`
4. Critical Hypoxemia (`SpO2 89.5%`) & Tachycardia -> `UNFIT`
5. Degraded Sensor Quality / Disagreement -> `CAUTION` (`UNCERTAIN` signal)
6. C5 Quality Gate Defect Recovery (Low Lighting -> Pass) -> `FIT`
7. C6 rPPG Disagreement (`> 12.0 bpm`) -> `CAUTION` (`UNCERTAIN` signal)

---

## 12. Testing, Packaging & Exhibition Deployment Runbook

### 12.1 Verification Commands
```bash
# 1. Python Unit & Integration Suite
pytest -m "not hardware" -v

# 2. Python Static Analysis
ruff check src tests scripts

# 3. Scenario End-to-End Verification
python scripts/run_scenarios.py

# 4. Regenerate Evidence Reports
python scripts/generate_evidence_reports.py

# 5. Firebase Cloud Functions Tests
cd firebase/functions && npm test && cd ../..

# 6. Desktop React/Electron Tests & Build
cd desktop && npm test -- --run && npm run build && cd ..
```

### 12.2 Packaging Self-Contained Executables
```bash
# Build PyInstaller Sidecar (dist-sidecar/chiron-sidecar/chiron-sidecar.exe)
python scripts/build_sidecar.py --name chiron-sidecar

# Package Windows Desktop App (desktop/release/win-unpacked/Chiron Pre-Op Screening.exe)
cd desktop && npm run package:win
```
Security invariant enforced by `build_sidecar.py` and `desktop/package.json`: `.env`, `serviceAccountKey.json`, and `*-firebase-adminsdk*.json` are strictly excluded from packaged bundles and loaded safely at runtime from `userData`.

### 12.3 Raspberry Pi 4 Exhibition Checklist
1. Boot Raspberry Pi 4 from `<= 5.0V` USB-C power bank, verify I2C bus 1 devices via `python scripts/verify_hardware.py --no-mock-fallback`.
2. Confirm calibration offsets (`config/calibration_offsets.json`) are calibrated and documented (without removing school lab instruments from the lab).
3. Connect Pi to portable mobile hotspot if testing live Firestore + Cloud Function FCM/email escalation; verify offline SQLite queueing when Wi-Fi is toggled off.
4. Keep printed **team member logbooks**, **dataset/rubric sheets** ([ml_evaluation_rubric.md](reports/ml_evaluation_rubric.md)), and calibration/benchmark reports ready at the booth.
