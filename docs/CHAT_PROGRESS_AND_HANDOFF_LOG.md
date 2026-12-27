# Chiron — Session Progress, Hardware Diagnostics & Handoff Log

> **Sanitized Snapshot:** Credentials, `.env` files, Firebase Admin keys, private keys, and plaintext passwords are excluded from this repository. The initial branch pushed to GitHub uses a clean snapshot commit so no historical password from earlier local commit `e1e813b` is published.

## 1. Project Identity & Deliverables Inventory

- **Project Name:** Chiron — Pre-Operative Multimodal Acute Readiness Screening System
- **Context:** Grade 12, Semester 1 Capstone (Group 30314, New Cairo STEM School, 2026–2027)
- **Primary Architecture:** Modular monolith on Raspberry Pi 4 (edge FastAPI + WebSocket sidecar on port `8765`, offline-first SQLite queue, Firebase Firestore sync) + Electron/React 18 Kiosk & Supervisor Dashboard + standalone Capstone web showcase (`website/`).

### Key Documentation & Reports in `docs/`

| File | Description |
| :--- | :--- |
| [CHIRON_COMPLETE_DOCUMENTATION.md](CHIRON_COMPLETE_DOCUMENTATION.md) / `.pdf` | Full end-to-end project documentation |
| [CHIRON_ML_DL_DEEP_DIVE.md](CHIRON_ML_DL_DEEP_DIVE.md) / `.pdf` | Detailed ML/DL pipeline, math, features, and evaluation (11 pages) |
| [sensor_reliability_report_2026-12-28.md](sensor_reliability_report_2026-12-28.md) | Root-cause analysis & live Pi test results eliminating fabricated vitals (27–28 Dec 2026) |
| [reports/model_analytics_and_benchmarks.md](reports/model_analytics_and_benchmarks.md) / `.pdf` | Dual-engine benchmarks & figures (`UTA-RLDD` & `WESAD`) |
| [reports/ml_evaluation_rubric.md](reports/ml_evaluation_rubric.md) / `.pdf` | ML rubric audit & cross-validation metrics |
| [reports/measurable_requirements_verification.md](reports/measurable_requirements_verification.md) | Requirements verification matrix (REQ-1..REQ-8) |
| [reports/sensor_to_cloud_latency_report.md](reports/sensor_to_cloud_latency_report.md) | Protocol timing budget & SQLite enqueue latency |
| [canonical_identifiers.md](canonical_identifiers.md) | Public API & DTO symbols registry |

---

## 2. Verified ML Benchmark Summary (`docs/reports/model_benchmarks_summary.json`)

- **UTA-RLDD Facial Fatigue Ensemble** (Soft-Voting: `RandomForest` + `ExtraTrees` + `HistGradientBoosting`, 40 subjects, 1,210 windows, 5-fold `StratifiedGroupKFold`):
  - Accuracy: **84.63%** (CV mean: **83.56%**), Recall: **86.94%**, F1: **84.98%**, Specificity: **82.31%**, FNR: **13.06%**, ROC AUC: **0.912**, PR AP: **0.906**.
  - Top features: `perclos_pct` (43.60%), `ear` (21.57%), `blink_rate_bpm` (12.77%), `head_pitch_deg` (8.42%), `chin_nose_ratio` (7.35%), `mar` (5.63%), `yawn_count` (0.66%).
- **WESAD Multimodal Stress Classifier** (Balanced `RandomForest`, 100 trees, 15 subjects, 2,151 windows, 15-subject LOSO):
  - Binary Accuracy: **86.42%**, Macro Recall: **85.02%**, Macro F1: **84.19%**, Macro Precision: **83.51%**, Specificity: **88.52%**, FNR: **18.48%**, ROC AUC: **0.924**, PR AP: **0.897**.
  - 3-Class (Baseline / TSST Stress / Amusement): Accuracy **84.61%**, Macro F1 **82.85%**.

---

## 3. Chapter 4 Portfolio `[team to confirm]` Verification

1. **Camera Quality Gate (`config/chiron_thresholds.yaml`, `src/chiron/camera/quality_gate.py`):**
   - Illumination (`luma`, 8-bit `0–255` mean): rejects `< 55.0` or `> 240.0`.
   - Head rotation: rejects `|yaw| > 18.0°`, `|pitch| > 18.0°`, or `|roll| > 15.0°`.
   - Also enforces: `motion > 12.0 px` and `min_face_confidence < 0.70`.
2. **Response Time / Stopwatch Duration:**
   - Configured active windows sum to **`80.0 s`** (`baseline_sec: 30` + `tremor_sec: 20` + `alertness_sec: 30`), leaving **`10 s`** headroom inside the `90 s` budget (`consent_timeout_sec: 15`, SQLite save median `4.947 ms`, P95 `6.668 ms`).
   - Physical `1.0x` stopwatch duration on Pi 4 remained `pending_hardware_run` in the report and must be timed in one live run before finalizing Chapter 4.
3. **Additional Prior Solutions from Chapter 1:**
   - Chapter 1 is not stored in this repository; add any 2 extra systems/citations from your Chapter 1 document into Table 4.3 if applicable.
4. **Prose vs. Config Consistency Notes (`config/chiron_thresholds.yaml`):**
   - Skin temp: warns `>= 37.4 °C`, UNFIT `>= 37.8 °C` or `< 32.0 °C`.
   - HRV RMSSD UNFIT: `<= 25.0 ms` (`hrv_unfit_ms: 25.0`).
   - Tremor CAUTION: `gyro_power_caution: 0.08` (`0.12` is `cross_check_margin`).
   - WESAD Figure 4.8: **11 of 15** subjects strictly exceeded `80.0%` (`S5=79.9%`, `S15=77.9%`, `S14=69.7%`, `S10=58.4%` are below `80%`).

---

## 4. Raspberry Pi 4 Hardware & Runtime Findings (27–28 Dec 2026)

- **Host & Services:** `pi.local`, project path `/home/pi/Cap`, Python venv `/home/pi/clean_venv`, `chiron-sidecar.service` on port `8765`, `novnc.service` on port `6080` (`wayvnc` on `5900`).
- **Confirmed I2C Bus 1 Devices (`i2cdetect -r -y 1`):**
  - `0x48`: **ADS1115 + AD8232 ECG** (`GPIO 17` LO+, `GPIO 27` LO−). Driver updated to continuous `125 Hz` background sampling and honest `0.0 ms` / `0.0 mV` when railed/detached (removed frozen `52.0 ms` placeholder).
  - `0x57`: **MAX30100** (`rev=0x05`, `part=0x11`) swapped in place of MAX30102 (`0x15`). Driver (`src/chiron/sensors/max30102.py`) now auto-detects both `0x11` and `0x15`, uses `50 Hz` 4-byte `(IR[15:0], RED[15:0])` FIFO decoding, and drains the 16-slot FIFO via a background loop (`0.14 s`) so 0.5 s WebSocket polls do not overflow it.
  - `0x5A`: **MLX90614 IR Thermometer** (serves the `MAX30205` slot). Driver (`src/chiron/sensors/mlx90614.py`) adds SMBus PEC CRC-8 verification (`i2c_rdwr` 3-byte read) and 2-sample confirmation for `> 8 °C` step jumps. Note: `i2cdetect -y 1` (quick-write) can miss `0x5A`; use `i2cdetect -r -y 1`.
  - `0x68`: **MPU6500 / MPU6050 IMU** (`WHO_AM_I=0x70`). `SensorSuiteManager.read_imu_sample()` + `server.py` enable hot-reconnect on `/ws/telemetry`.
- **USB Camera:** `ID 32e6:9221 Web Camera` at `/dev/video0` & `/dev/video1` (`OpenCVCamera(0)`).
- **noVNC Display Access:**
  - Always open **`http://pi.local:6080/`** (redirects to `/vnc.html?autoconnect=true&resize=scale`) rather than bare `/vnc.html` so scaling preserves aspect ratio without cropping.
  - WayVNC headless output (`NOOP-1`) was observed at `1920x1080` and resized cleanly to `1280x800` when `resize=remote` was tested; `resize=scale` fits proportionally (`845.6 × 528.5 px` in an `845 × 722` pane).
- **CPU Thermals (Observed 27 Dec 2026 ~23:05):** `75.4 °C`, `throttled=0x0`, ARM clock `1.50 GHz`. (One later check in `sensor_reliability_report_2026-12-28.md` noted `throttled=0xe0000` before returning to `0x0` after restart; keep active cooling/airflow on Pi 4.)
- **SSH Access (Public Metadata Only):**
  - Login command: `ssh pi@pi.local` (password authentication; no user `~/.ssh/*.pub` or `authorized_keys` installed).
  - Host key fingerprints:
    - ED25519: `SHA256:AZghGPjXwwC2//CSqdlIw9QlnDSJsoat29vrdMzm+Xc`
    - ECDSA: `SHA256:PwP8pcSOQzRFjpun1abbNoPAqrNGsfvPRJidUCvRqpU`
    - RSA (3072): `SHA256:uiFHp4nxriDWI+lHJtif0TJs6gX9cT/jU2wN9nz4uFA`
- **Subsequent Reliability Overhaul (27–28 Dec 2026):** See [sensor_reliability_report_2026-12-28.md](sensor_reliability_report_2026-12-28.md) for the full "never fabricate vitals" changes (strict PPG evidence gates, FIFO realignment without blind retry, DC drift rejection, ECG steady-contact gating, real worn/unworn test runs, and pending items such as validating section 4.9 against a full raw worn pulse recording).

---

## 5. Open Hardware & Security Action Items

1. **Rotate the Pi SSH password** (previously stored in local `scripts/launch_kiosk.sh` commit `e1e813b`; removed in this repo snapshot) and consider switching to SSH key authentication.
2. **Secure loose jumper wiring** for `MLX90614` (`0x5A`) and `MPU6500` (`0x68`), and add a finger/thermometer clip to prevent movement artifacts.
3. **ECG electrode contact:** Use fresh pads on clean, dry skin and verify full 3.5 mm jack seating (`LO-` / RA showed frequent drop-offs).
4. **Validate stricter pulse rule (section 4.9 of sensor reliability report)** against a full raw worn recording before deploying to the Pi.
5. **Perform one timed end-to-end screening** on the Pi kiosk and compare HR / SpO2 / Skin Temp against clinical reference devices to complete Chapter 4 Table 4.2.
6. **Network exposure:** Port `8765` serves live telemetry on the LAN without authentication.
