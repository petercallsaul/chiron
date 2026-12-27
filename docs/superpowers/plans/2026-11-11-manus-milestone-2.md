# Chiron Milestone 2 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` with `antigravity-orchestrator-worker` module batching, `/fullstack` skill gating, and strict TDD (`superpowers:test-driven-development`).

**Goal:** Implement cross-platform camera backends (`OpenCVCamera` for Windows/Linux USB webcams, `PiCamera2Driver` for Raspberry Pi CSI cameras, and `CameraManager`), C5 pre-step camera quality gate (`evaluate_quality_gate`), and C1–C3 facial alertness extractors (EAR, blink rate, PERCLOS, MAR yawning, head pitch, and chin-to-nose ratio -> `EyeAlertnessFeatures`), plus plain-English `docs/modules/` guides and Windows/CI offline tests.

**Fullstack Skill Matrix (M2):**
- **Active in M2:** `fullstack`, `antigravity-orchestrator-worker`, `superpowers:writing-plans`, `superpowers:test-driven-development`, `superpowers:verification-before-completion`.
- **Deferred to UI / M5 (or pending sign-in):** `mobbin` (requires user sign-in via Plugin Manager card before screen references), `figma`, `firebase`, `vercel:react-best-practices`, `chrome-devtools-plugin`.
- **Excluded (Domain Mismatch):** `android-cli`, `science/*`, `canva`, `google-maps-platform`, `bigquery-*`, `harness-antigravity`.

---

### Task M2.1: Cross-Platform Camera Drivers & Manager (`chiron.camera`)

- **Files:** `src/chiron/camera/opencv_camera.py`, `src/chiron/camera/picamera2_driver.py`, `src/chiron/camera/manager.py`, `tests/unit/test_camera_drivers.py`, `tests/hardware/test_pi_camera.py`, `docs/modules/camera_drivers.md`.
- **TDD RED:** Test `OpenCVCamera` BGR->RGB conversion, luma calculation, failed device open guard (`CameraIOError`), injected capture factory; test `PiCamera2Driver` lazy import failure guard on Windows; test `CameraManager` `"mock"` vs `"opencv"` mode switching.

### Task M2.2: C5 Camera Quality Gate (`chiron.camera.quality_gate`)

- **Files:** `src/chiron/camera/quality_gate.py`, `tests/unit/test_quality_gate.py`, `docs/modules/camera_quality_gate.md`, update `src/chiron/api/server.py` to reuse shared helper.
- **TDD RED:** Test `evaluate_quality_gate` against all `CameraDefect` cases (`DARK`, `NO_FACE`, `TILTED`, `HIGH_MOTION`, overexposed luma, low confidence, `NONE` passing) using `config/chiron_thresholds.yaml`.

### Task M2.3: C1–C3 Face Alertness Features (`chiron.camera.face_metrics`)

- **Files:** `src/chiron/camera/face_metrics.py`, `tests/unit/test_face_metrics.py`, `docs/modules/camera_face_alertness.md`.
- **TDD RED:** Test `compute_eye_aspect_ratio`, `compute_mouth_aspect_ratio`, `compute_head_pose_and_chin_ratio`, `EyeAlertnessTracker` (blink counting, PERCLOS %, sustained yawn counting above `yawn_min_duration_sec`, head droop detection), and synthetic-landmark `FaceMeshBackend` injection without requiring physical camera or downloaded model blobs in unit tests.
