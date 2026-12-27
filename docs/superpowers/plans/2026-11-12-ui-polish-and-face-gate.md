# Desktop Icon, Frameless Light Topbar & C5 Head-Pose Gate Fix Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the default Electron icon with a custom multi-size Chiron clinical icon, remove the dark Windows titlebar cleanly, and fix the C5 face-gate pitch bias and lock contention causing centered faces to stay orange.

**Architecture:**
1. Calibrate `_POSE_MODEL_3D` in `src/chiron/camera/face_metrics.py` so frontal faces report ~`0°–5°` pitch while preserving angle tracking and existing `chin_nose_ratio` behavior; fix `evaluate_live_quality_gate` in `src/chiron/api/screening_runner.py` so lock contention on `wait_for_lock=False` preserves cached live gate state rather than overwriting `face_detected=False`.
2. Render a custom multi-size clinical icon (`desktop/build/icon.ico`, `desktop/build/icon.png`, `desktop/public/chiron-icon.png`) and brand `IconChironMark` component matching the indigo (`#3E36B0`–`#5249D6`) + clinical teal (`#128983`) workstation palette.
3. Configure `BrowserWindow` in `desktop/electron/main.ts` with `titleBarStyle: "hidden"` and light `titleBarOverlay`, wire app icons in `package.json` and `main.ts`, show active `guidance_messages` in `CameraViewport` (`StatusShell.tsx`), verify all suites, and rebuild Windows installers.

**Tech Stack:** Python (`OpenCV`, `Pillow`, `pytest`), Electron 33, React 18, TypeScript, Vitest, `electron-builder`.

## Global Constraints
- Keep `C:` free of large temp caches; build artifacts stay in `D:\Cap`.
- Preserve clinical safety thresholds in `config/chiron_thresholds.yaml` (`max_pitch_deg: 18.0`, `max_yaw_deg: 18.0`, `max_roll_deg: 15.0`, `min_luma: 55.0`, `max_motion_px: 12.0`).
- Web tests running in `vitest` (without `window.chironDesktop`) and Electron desktop windows must both lay out cleanly without button overlap.

## Review Focus
- Straight-on frontal human faces (`eyes ~40px above nose`, `chin ~85px below nose`) must return `abs(pitch_deg) < 10°` and pass C5 when centered and well-lit.
- Synthetic `chin_drop=140.0` fixture in `test_face_metrics.py` must continue passing C5 gate.
- `evaluate_live_quality_gate(..., wait_for_lock=False)` during `vision_lock` contention must not wipe a prior real-camera `face_detected=True` gate to `False`.
- Preview panel must show actionable `guidance_messages` whenever `qg` exists and `!qg.passed`.
- Frameless topbar must stay draggable while keeping header pills/switches clickable (`no-drag`) and clear of Windows `titleBarOverlay` controls.

---

### Task 1: Fix C5 Frontal Pitch Calibration & Live Gate Lock Contention

**Files:**
- Modify: `src/chiron/camera/face_metrics.py:27-37`
- Modify: `src/chiron/api/screening_runner.py:149-197`
- Test: `tests/unit/test_face_metrics.py`
- Test: `tests/unit/test_quality_gate.py`

- [ ] **Step 1: Write failing regression tests** covering realistic frontal human face landmarks passing C5 pitch (`abs(pitch_deg) <= 10.0`, `qg.passed is True`) and `evaluate_live_quality_gate(..., wait_for_lock=False)` preserving `state.latest_gate` when `state.vision_lock` is busy.
- [ ] **Step 2: Run pytest on targeted test files to verify failure.**
- [ ] **Step 3: Calibrate `_POSE_MODEL_3D` in `src/chiron/camera/face_metrics.py` and handle `vision_lock` contention cleanly in `src/chiron/api/screening_runner.py`.**
- [ ] **Step 4: Run `pytest tests/unit/test_face_metrics.py tests/unit/test_quality_gate.py -v` and confirm PASS.**

### Task 2: Custom Chiron App Icon Generation & Wiring

**Files:**
- Create: `scripts/generate_app_icon.py`
- Create: `desktop/build/icon.png` (256x256 / 512x512 master), `desktop/build/icon.ico` (16..256 multi-size), `desktop/public/chiron-icon.png`
- Modify: `desktop/package.json:35-106`
- Modify: `desktop/electron/main.ts:88-115`
- Modify: `desktop/index.html`
- Modify: `desktop/src/components/Icons.tsx` & `desktop/src/App.tsx`

- [ ] **Step 1: Create `scripts/generate_app_icon.py` using Pillow** to render the multi-size clinical Chiron shield + AD8232 ECG pulse icon (`icon.ico`, `icon.png`, `chiron-icon.png`) and run it.
- [ ] **Step 2: Verify generated `.ico` and `.png` files** (`PIL.Image.open` checks sizes/layers) and add `IconChironMark` to `desktop/src/components/Icons.tsx`, wire `<link rel="icon">` in `desktop/index.html`, sidebar logo in `desktop/src/App.tsx`, `BrowserWindow` `icon` in `desktop/electron/main.ts`, and `build.icon` / `win.icon` / `linux.icon` in `desktop/package.json`.

### Task 3: Remove Black Windows Titlebar & Show Preview Guidance

**Files:**
- Modify: `desktop/electron/main.ts:88-104`
- Modify: `desktop/src/App.tsx:578-589`
- Modify: `desktop/src/components/StatusShell.tsx:349-372`
- Modify: `desktop/src/styles/theme.css:150-190,382-460,1370-1460`
- Test: `desktop/src/workstationUi.test.tsx`

- [ ] **Step 1: Add failing vitest assertion** verifying `CameraViewport` displays `qg.guidance_messages` when `qg.face_detected` is true and `!qg.passed`.
- [ ] **Step 2: Run `npm test` in `desktop/` to observe expected failure.**
- [ ] **Step 3: Configure `titleBarStyle: "hidden"` + light `titleBarOverlay` in `desktop/electron/main.ts`, add `has-window-overlay` drag/padding styles in `App.tsx` & `theme.css`, and render `qg.guidance_messages` pill strip in `StatusShell.tsx`.**
- [ ] **Step 4: Run `npm test`, `ruff check`, `scripts/run_scenarios.py`, `pytest -m "not hardware" -q`, rebuild `package:win`, and verify release artifacts & packaged sidecar smoke test.**
