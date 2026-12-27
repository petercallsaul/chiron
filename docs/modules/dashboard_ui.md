# Chiron Module Guide: Desktop Kiosk & Supervisor Dashboard (`desktop/` & `chiron.api`)

> **Audience:** High-school STEM capstone presentation & science-fair defense  
> **Scope:** Electron shell (`desktop/electron/`), React 18 UI (`desktop/src/App.tsx`, `KioskViews.tsx`, `DashboardViews.tsx`, `engineClient.ts`, `firebaseClient.ts`), and local FastAPI + WebSocket sidecar (`src/chiron/api/server.py`, `screening_runner.py`).

---

## 1. What This Module Does

Chiron runs natively on **both Windows PCs and Raspberry Pi 4 (Linux)** using an **Electron + React 18 frontend** paired with a **Python FastAPI sidecar** on `http://127.0.0.1:8765`:

- **Screening Kiosk Mode (`"kiosk"`):** Guides a surgeon through all 6 stages inside `<= 90 seconds` using a live stage stepper and 44 px+ touch-friendly controls:
  1. `CONSENT`: Privacy notice ("zero raw video is stored") + surgeon selector + optional `0.02x` accelerated demo timer (`~1.6 s`).
  2. `QUALITY_GATE` (C5): Blocks until face detection, lighting (`55–240` luma), head pose, and stillness pass, showing actionable guidance if a defect exists.
  3. `BASELINE` (`30 s`): Live HR, SpO2, skin temperature, and AD8232 ECG/HRV acquisition.
  4. `TREMOR` (`20 s`): Extended-hands gyro FFT + C4 MediaPipe hand cross-check.
  5. `ALERTNESS` (`30 s`): Ocular EAR/PERCLOS/yawning/head-droop check (C1–C3).
  6. `RESULT`: Displays color/shape-coded `FIT`, `CAUTION` (with live 15:00 re-test countdown), or `UNFIT` (supervisor escalation alert + suggested on-call replacement), plus per-signal verdicts.
- **Supervisor Command Dashboard (`"dashboard"`):** Three tabbed operational views:
  - **History:** KPI totals (`FIT`, `CAUTION`, `UNFIT`), cloud/offline mirror indicator, pending queue count, **Flush Sync Queue** button, and searchable table of recent assessments.
  - **On-Call Roster:** Create, toggle availability, or delete shift entries synced locally and optionally to Firestore.
  - **Alert Log:** Displays `UNFIT` supervisor alerts, suggested replacement surgeon, and one-click **Acknowledge** transition.

---

## 2. Protocol Timing Budget (`<= 90 s`)

From `config/chiron_thresholds.yaml`:
- `baseline_sec`: **30 s**
- `tremor_sec`: **20 s**
- `alertness_sec`: **30 s**
- Active data acquisition total: **80 s** (`<= 90 s` cap leaves **10 s** budget for consent acknowledgment and C5 alignment).
- In FastAPI sidecar demo mode, `time_scale` accepts `0.001..2.0` (`0.02` compresses 80 s into `1.6 s` so automated integration tests and live demos run rapidly without altering the mathematical pipeline).

---

## 3. Sidecar REST & WebSocket Contract (`127.0.0.1:8765`)

| Method / Path | Purpose |
| :--- | :--- |
| `GET /api/v1/health` | Sidecar mode, platform, pending sync count, `cloud_enabled` flag |
| `GET /api/v1/session/current` | Live `AssessmentSession` stage, elapsed counters, and final `result` |
| `POST /api/v1/session/start` | Begins a session (`surgeon_id`, `time_scale`, `auto_advance`) |
| `POST /api/v1/session/consent` | Records consent and launches `run_screening_session` |
| `POST /api/v1/session/abort` | Cancels runner task cleanly and sets stage `ABORTED` |
| `POST /api/v1/mock/profile` | Switches simulated `MockProfile` and C5 `CameraDefect` live |
| `GET /api/v1/assessments`, `/alerts`, `/roster`, `/surgeons` | Dashboard read endpoints |
| `POST /api/v1/roster`, `DELETE /api/v1/roster/{roster_id}` | On-call shift management |
| `POST /api/v1/alerts/{alert_id}/acknowledge` | Records supervisor alert acknowledgement |
| `POST /api/v1/sync/flush` | Pushes pending SQLite queue assessments to Firestore |
| `WS /ws/telemetry` | `0.5 s` WebSocket stream of `TelemetryFrame` (vitals, gyro, C5 luma/pass) |

---

## 4. How It Is Tested

- `tests/integration/test_api_server.py` & `tests/integration/test_screening_flow.py`: Test full end-to-end sidecar runs for `FIT`, `CAUTION_FATIGUE`, `UNFIT_TREMOR` (replacement auto-selected), `UNCERTAIN`, C5 gate blocking until lighting recovers, roster CRUD, and alert acknowledgement.
- `desktop/src/App.test.tsx`: Vitest + React Testing Library suite verifying kiosk/dashboard tab switching, `UNFIT` replacement banner, `CAUTION` `15:00` countdown timer, roster creation, alert acknowledgement, and live simulation profile/defect selectors.
- TypeScript compiler (`npx tsc --noEmit`) & Vite production bundle (`npm run build:renderer`).

---

## 5. Likely Judge Questions & Answers

**Q: Why separate Electron/React from the Python engine instead of writing computer vision in JavaScript?**  
*A:* Python gives native access to OpenCV, MediaPipe, SciPy FFTs, scikit-learn models, and Raspberry Pi `smbus2` / `picamera2` hardware drivers, while React + Electron delivers a crisp cross-platform Windows/Pi kiosk UI over local HTTP/WebSockets (`127.0.0.1:8765`).

**Q: How can a user test "inputs change outputs" on a demo laptop without real surgical hardware?**  
*A:* Using the **Simulation Profile** (`fit`, `caution_fatigue`, `unfit_tremor`, `unfit_vitals`, `uncertain`) and **C5 Camera Condition** (`dark`, `no_face`, `tilted`, `high_motion`) selectors in the Kiosk. Changing inputs updates live WebSocket readings immediately and drives different readiness verdicts cleanly through the real fusion engine.
