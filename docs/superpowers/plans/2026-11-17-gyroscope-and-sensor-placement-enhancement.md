# Implementation Plan: Gyroscope UI Integration, Enhanced Whole-Body Sensor Diagram & Full Project Audit

**Goal:** Integrate a dedicated real-time Gyroscope telemetry card into all dashboard versions (Kiosk UI, Supervisor Dashboard, and standalone Pi dashboard), restore and enhance the anatomical whole-body sensor wearing placement diagram for baseline screening, and verify all sensors on the physical Raspberry Pi.

---

## 1. File Structure & Responsibilities

| File Path | Responsibility |
|:---|:---|
| `src/chiron/core/schemas.py` | Add `accel_g` to `TelemetryFrame` schema alongside `gyro_dps`. |
| `src/chiron/api/server.py` | Stream both `gyro_dps` and `accel_g` via `/ws/telemetry`. |
| `desktop/src/types/chiron.ts` | Add `accel_g` to `TelemetryFrame` TypeScript interface. |
| `desktop/src/components/KioskViews.tsx` | Add **IMU · Gyroscope** spark card with magnitude, triaxial readout, and history sparkline in `LiveBiometricSidebar`. |
| `desktop/src/components/StatusShell.tsx` | Restore and enhance anatomical whole-body/upper-body `SensorWearingIllustration` with Einthoven's Triangle, AD8232 ECG leads, MPU6050/6500 IMU, PPG clip, and MLX90614 temp. |
| `desktop/src/components/DashboardViews.tsx` | Add real-time hardware telemetry status & gyro metrics to the Supervisor Overview tab. |
| `pi_sensors_dash.py` | Enhance standalone dashboard with vector magnitudes, triaxial breakdown, and stability metrics. |

---

## 2. Step-by-Step Execution Tasks

### Task 1: Backend Telemetry Schema & Pipeline
- **Step 1:** In `src/chiron/core/schemas.py`, update `TelemetryFrame` to include `accel_g: tuple[float, float, float] = (0.0, 0.0, 0.0)`.
- **Step 2:** In `src/chiron/api/server.py`, update `_read_ws_sensors` to extract `accel_g` from `imu_sample` (`ax_g`, `ay_g`, `az_g`) with float sanitization.
- **Step 3:** Run backend unit tests (`uv run pytest tests/unit/test_core_schemas.py tests/unit/test_sensor_drivers.py`) to confirm zero regressions.

### Task 2: Kiosk Live Biometric Sidebar Gyroscope Card
- **Step 1:** In `desktop/src/types/chiron.ts`, add `accel_g?: [number, number, number]` to `TelemetryFrame`.
- **Step 2:** In `desktop/src/components/KioskViews.tsx`, update `LiveBiometricSidebar`:
  - Add `gyro: number[]` to history state buffer (tracking gyro norm $\lVert\vec{\omega}\rVert$).
  - Render a 5th card: `IMU · Gyroscope` with `IconActivity`, displaying $\lVert\vec{\omega}\rVert\text{ deg/s}$, subtext `X: ±0.0 · Y: ±0.0 · Z: ±0.0 °/s`, stability sparkline, and stability threshold bar.
- **Step 3:** Update `desktop/src/styles/theme.css` to ensure 5-card grid flows cleanly and responsively.

### Task 3: Enhanced Anatomical Whole-Body Sensor Wearing Diagram
- **Step 1:** In `desktop/src/components/StatusShell.tsx`, replace the hand-only outline in `SensorWearingIllustration` with the enhanced anatomical upper-body & torso silhouette.
- **Step 2:** Include:
  - Anatomical head, neck, clavicles, shoulders, and torso contour.
  - Einthoven's Triangle vectors across chest (RA subclavicular red, LA subclavicular yellow, RL lower abdomen green).
  - AD8232 front-end sensor chip and lead paths.
  - Dominant wrist/forearm MPU-6050/6500 IMU badge with live triaxial gyro readout.
  - Finger pulse oximeter clip on index finger with live $\text{SpO}_2$.
  - Forehead / skin temperature probe with live skin temperature.
  - Neon clinical blueprint HUD grid, glow filters, and sharp labels.

### Task 4: Standalone Pi Dashboard & Supervisor Telemetry Overview
- **Step 1:** In `pi_sensors_dash.py`, enhance the Gyro card with triaxial magnitude $\lVert\vec{\omega}\rVert$, axis breakdown, and stability indicator.
- **Step 2:** In `desktop/src/components/DashboardViews.tsx`, add a live hardware telemetry widget in the Overview tab.

### Task 5: Build, Test & Deploy to Raspberry Pi
- **Step 1:** Run `npm test --prefix desktop -- --run` to verify all frontend unit tests pass.
- **Step 2:** Run `npm run build --prefix desktop` to produce production `dist/` bundle.
- **Step 3:** Deploy updated files (`server.py`, `schemas.py`, `pi_sensors_dash.py`, and `desktop/dist/`) to the Raspberry Pi over SFTP.
- **Step 4:** Restart `chiron-sidecar.service` on the Pi and refresh the kiosk view.
- **Step 5:** Capture live Wayland screenshot via `grim` to verify the physical screen.
