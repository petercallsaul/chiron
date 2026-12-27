# Design: MediaPipe Vision Assets, ML Readiness, Standalone Windows `.exe`, and Offline Pi Hardening

**Date:** `2026-11-11`  
**Status:** Ready for user approval (builder-checked, `1B + 2B + 3A` applied)

---

## 1. Intent & Why

Although Chiron software and mock test suites pass cleanly, four deployment gaps remain:
1. `d:\Cap\models\` does not exist; `.venv` runs `mediapipe 1.2.2` (Tasks API only, `hasattr(mp, "solutions") == False`), so any real-camera run fails without `face_landmarker.task` and `hand_landmarker.task`.
2. Neither ML model (`fatigue_model.joblib`, `stress_model.joblib`) has been trained on real data yet. The user started and paused downloading `WESAD.zip` (`28.3 MB` saved at `d:\Cap\datasets\raw\WESAD.zip` for later resume), so right now both classifiers legitimately remain `pending_real_data`, while the training and runtime pipelines should be fully hardened for when `WESAD` / `UTA-RLDD` models exist.
3. [`desktop/`](file:///d:/Cap/desktop) only contains compiled JS bundles (`dist/` and `dist-electron/`) with no `electron-builder` dependency or bundled Python sidecar—there is no standalone double-click Windows `.exe`.
4. No physical Raspberry Pi 4 or I2C sensors are present now, and `scripts/setup_raspberry_pi.sh` installs `mediapipe>=0.10.14` without provisioning the `.task` vision files needed on Pi cameras.

This design closes all four gaps honestly while protecting `C:` free disk space (`~1.83 GB` free vs `~74.5 GB` free on `D:`).

---

## 2. Scope: Goals, Non-Goals & Anti-Goals

### Goals
1. **Workstream 1 — Vision Assets & Live Laptop Webcam Verification:**
   - Download official Google MediaPipe assets (`face_landmarker.task` `3.58 MB`, `hand_landmarker.task` `7.46 MB`) into `d:\Cap\models\`.
   - Create and run a live laptop camera check (`HP Full-HD Camera`, `camera_index: 0`) testing OpenCV frame capture, luminance, MediaPipe FaceLandmarker + HandLandmarker inference, and C5 quality gate telemetry.
2. **Workstream 2 — ML Readiness (`1B` + `2B`) & Preserved Partial `WESAD.zip`:**
   - Leave `d:\Cap\datasets\raw\WESAD.zip` (`28.3 MB`) untouched on `D:` for later `curl -C -` resume, and verify both `scripts/train_stress.py --smoke` and `scripts/train_fatigue.py --smoke` without fabricating real `.joblib` weights.
   - **Decision `1B` (WESAD LOSO Model Selection):** Update [`src/chiron/ml/stress_pipeline.py`](file:///d:/Cap/src/chiron/ml/stress_pipeline.py) and [`scripts/train_stress.py`](file:///d:/Cap/scripts/train_stress.py) so when trained on real/provided features, if baseline `LogisticRegression` falls short of `REQ-4` (`Accuracy >= 80.0%`, `FNR <= 10.0%`), the trainer evaluates strong wrist-compatible scikit-learn candidates (`RandomForestClassifier`, `HistGradientBoostingClassifier`, tuned `LogisticRegression`) via strict Leave-One-Subject-Out CV and exports the highest-scoring honest model while keeping the 12-feature contract unchanged.
   - **Decision `2B` (Mock Physiological Realism):** Update mock peripheral skin temperature in [`src/chiron/sensors/mock_sensors.py`](file:///d:/Cap/src/chiron/sensors/mock_sensors.py) (`MockProfile.FIT` to realistic wrist skin temp `33.5 °C`, well within `[32.0, 37.4] °C` configured bounds) and mock baseline waveforms in [`src/chiron/api/screening_runner.py`](file:///d:/Cap/src/chiron/api/screening_runner.py) (adding subtle physiological beat-to-beat HRV variance to `bvp_proxy` and realistic minor wrist micro-motion jitter to `acc_g` in mock mode instead of `0 ms` SDNN / zero-variance gravity), so future `models/stress_model.joblib` weights work seamlessly in both `--mode mock` and `--mode hardware`.
   - Update [`scripts/generate_evidence_reports.py`](file:///d:/Cap/scripts/generate_evidence_reports.py) to support isolated test `repo_root` overrides and parse actual LOSO metrics from `docs/reports/stress_model_report.md` once real WESAD training completes later, keeping `pending_real_data` honest today.
3. **Workstream 3 — Standalone Offline-Safe Windows `.exe` (`3A`):**
   - **Resource & Writable Storage Split:** Add [`src/chiron/core/paths.py`](file:///d:/Cap/src/chiron/core/paths.py) `resolve_resource_root()` (checking `CHIRON_RESOURCE_ROOT` -> PyInstaller `sys._MEIPASS` -> repo root) and replace hardcoded `Path(__file__).resolve().parents[3]` in `server.py`, `calibration.py`, `face_metrics.py`, `hands_tremor.py`, `fatigue_inference.py`, and `stress_inference.py`.
   - **Decision `3A` (Secure Offline `.exe` + Optional `userData` Cloud Keys):** Packaged builds NEVER include `manus-firebase-adminsdk.json` or `.env`. Electron passes `CHIRON_DB_PATH` (`app.getPath("userData")/chiron_local.db`) and `CHIRON_RESOURCE_ROOT`. [`create_app`](file:///d:/Cap/src/chiron/api/server.py#L91) checks `resolved_db_path.parent / ".env"` first (resolving relative `GOOGLE_APPLICATION_CREDENTIALS` relative to that folder), then `resolve_resource_root() / ".env"`, so copying keys into `%APPDATA%\chiron-desktop\` enables live Firestore sync on a trusted machine while distributing zero secrets in `.exe`. (Vite retains public web `VITE_FIREBASE_*` client config in renderer assets.)
   - **PyInstaller `--onedir` Sidecar + `electron-builder`:** Install `pyinstaller` into `.venv` (`uv`) and `electron-builder` into `desktop/`, build `chiron-sidecar.exe` via `--onedir` into `d:\Cap\dist-sidecar\chiron-sidecar\`, update [`PythonSidecarManager`](file:///d:/Cap/desktop/electron/sidecar.ts) & [`desktop/electron/main.ts`](file:///d:/Cap/desktop/electron/main.ts) to spawn packaged `resources/sidecar/chiron-sidecar.exe` with `--config-dir` & `--db-path`, route all build/npm caches & temps to `D:\Cap\.build-cache\`, and package **both Setup (`nsis`) + Portable (`.exe`)** in [`d:\Cap\desktop\release\`](file:///d:/Cap/desktop).
4. **Workstream 4 — Offline Raspberry Pi 4 Hardening & Verification:**
   - Update [`scripts/setup_raspberry_pi.sh`](file:///d:/Cap/scripts/setup_raspberry_pi.sh) to automatically check/download `face_landmarker.task` & `hand_landmarker.task` into `$CHIRON_DIR/models/` if absent (warning cleanly if offline) and update [`docs/modules/hardware_and_pi.md`](file:///d:/Cap/docs/modules/hardware_and_pi.md) & [`docs/datasets/WESAD_README.md`](file:///d:/Cap/docs/datasets/WESAD_README.md) with resume command (`curl.exe -C -`) and Pi Electron kiosk setup notes.

### Non-Goals & Anti-Goals
- Do **not** delete paused `d:\Cap\datasets\raw\WESAD.zip`.
- Do **not** save synthetic `.joblib` models into `models/` or remove `pending_real_data` flags for untrained datasets.
- Do **not** exhaust `C:` (`1.83 GB` free) with caches, build temps, or downloaded files.
- Do **not** invent physical Pi 4 I2C/CSI timings (`pending_hardware_run`).
- Do **not** cross-build Linux ARM64 `.deb`/`.AppImage` packages on Windows (Pi packages/runs directly on Pi OS).

---

## 3. Architecture & Calls Made

| Decision / Call | Choice | Rationale |
| :--- | :--- | :--- |
| **Builder Check #1 -> `1B`** | LOSO candidate search inside `stress_pipeline.py` (user approved) | Tries `LogisticRegression` first, searches stronger wrist-safe models if LOSO misses `REQ-4`, keeps 12-feature inference contract intact. |
| **Builder Check #2 -> `2B`** | Physiologically realistic mock wrist signals (user approved) | Subtle HRV jitter + `33.5 °C` wrist skin temp ensures future `stress_model.joblib` runs cleanly in `--mode mock` demos without breaking tests. |
| **Builder Check #3 -> `3A`** | No embedded Admin SDK key; `userData` `.env` override (user approved) | Protects `manus-firebase-adminsdk.json` while enabling instant optional cloud sync in `%APPDATA%\chiron-desktop\`. |
| **Minor Call: Sidecar Packaging** | PyInstaller `--onedir` (`chiron-sidecar.exe`) instead of `--onefile` | Avoids unpacking ~200 MB into `C:` `%TEMP%` on every launch and cuts app boot delay cleanly. |
| **Minor Call: Windows Targets** | Build both `nsis` Installer + `portable` `.exe` | Already configured in [`desktop/package.json`](file:///d:/Cap/desktop/package.json#L55-L60) and fits easily on `D:`. |
| **Minor Call: `.gitignore`** | Ignore `.build-cache/`, `dist-sidecar/`, `build/` | Keeps temporary PyInstaller and Electron build caches out of Git status cleanly. |

---

## 4. Verification Plan

1. **Automated Code & Suites (post-final-edit):**
   - `ruff check src tests scripts` -> 0 errors.
   - `pytest -m "not hardware" -v` -> all pass (including new unit tests for `resolve_resource_root()`, `userData` `.env` override order, `stress_pipeline.py` `1B` candidate search, mock physiological HRV/temp `2B`, `generate_evidence_reports` repo-root isolation & real report parsing, and `setup_raspberry_pi.sh` `.task` checks).
   - `scripts/run_scenarios.py` -> `7/7` scenarios `PASS`.
   - `scripts/train_stress.py --smoke` and `scripts/train_fatigue.py --smoke` -> exit `0` without writing to `models/`.
   - `scripts/generate_evidence_reports.py --probe-cloud` -> succeeds (`pending_real_data` preserved for untrained ML models; real Firestore read-only probe verified).
   - `firebase/functions` `npm test` -> `2/2` pass.
   - `desktop` `npx tsc --noEmit` + `npm test` + `npm run package:win` -> builds NSIS + Portable `.exe` in `d:\Cap\desktop\release\` while keeping `C:` free space intact.
2. **Real Live Camera Smoke Check (Windows PC):**
   - Capture live frames from `HP Full-HD Camera` (`index 0`) and run `MediaPipeFaceMeshBackend` + `MediaPipeHandsBackend` + quality gate check using `models/face_landmarker.task` & `models/hand_landmarker.task`, reporting exact measured FPS, luma, resolution, and landmark detection status.
3. **Packaged `.exe` & Sidecar Verification:**
   - Launch `chiron-sidecar.exe --mode mock --port 18765 --db-path <tmp>` directly -> `GET /health` `200`, clean terminate.
   - Launch packaged Electron (`desktop/release/win-unpacked/Chiron Pre-Op Screening.exe`) briefly -> confirm `127.0.0.1:8765/health` `200`, close cleanly, confirm zero orphaned `chiron-sidecar.exe` processes, then remove temporary `D:\Cap\.build-cache\`.
