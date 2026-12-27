# Chiron Milestone 3 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` with `antigravity-orchestrator-worker` module batching, `/fullstack` skill gating, and strict TDD (`superpowers:test-driven-development`).

**Goal:** Implement the 20 s hand-steadiness pipeline: 4–12 Hz gyroscope FFT tremor analyzer (`chiron.ml.tremor_fft`), C4 MediaPipe Hands video tremor extractor (`chiron.camera.hands_tremor`), deterministic gyro-vs-camera cross-check returning `TremorResult` (`UNCERTAIN` + `retest_required=True` when disagreement exceeds `cross_check_margin`), and plain-English module docs.

**Fullstack Skill Matrix (M3):**
- **Active in M3:** `fullstack`, `antigravity-orchestrator-worker`, `superpowers:writing-plans`, `superpowers:test-driven-development`, `superpowers:verification-before-completion`.
- **Deferred to M5 / Sign-in:** `mobbin` (awaiting user sign-in via Plugin Manager card), `figma`, `firebase`, `vercel:react-best-practices`, `chrome-devtools-plugin`.
- **Excluded (Domain Mismatch):** `android-cli`, `science/*`, `canva`, `google-maps-platform`, `bigquery-*`, `harness-antigravity`.

---

### Task M3.1: Gyroscope 4–12 Hz FFT Tremor & Cross-Check (`chiron.ml.tremor_fft`)

- **Files:** `src/chiron/ml/__init__.py`, `src/chiron/ml/tremor_fft.py`, `tests/unit/test_tremor_fft.py`, `docs/modules/tremor_analysis.md`.
- **TDD RED:** Test dominant frequency detection (`6.5 Hz` & `8.0 Hz` synthetic sinusoids), calibrated `[0, 1]` 4–12 Hz band power scaling (`steady` -> `< 0.08`, `caution` -> `[0.08, 0.20)`, `unfit` -> `>= 0.20`), Nyquist clamping, and `evaluate_tremor_cross_check` verdicts (`OK`, `WARN`, `FAIL`, and `UNCERTAIN` + `retest_required=True` on disagreement `> cross_check_margin`).

### Task M3.2: Camera Hands Tremor — C4 (`chiron.camera.hands_tremor`) & Sidecar Integration

- **Files:** `src/chiron/camera/hands_tremor.py`, `tests/unit/test_hands_tremor.py`, `docs/modules/camera_hands_tremor.md`, update `src/chiron/camera/mock_camera.py` (or test fixtures) & `docs/canonical_identifiers.md` cleanly.
- **TDD RED:** Test palm-scale normalized hand landmark extraction (wrist + fingertip indices `[0, 4, 8, 12, 16, 20]`), distance invariance when camera distance doubles, 4–12 Hz camera tremor band energy calculation from time-series landmark trajectories, missing-hand `UNCERTAIN` guard, and end-to-end `HandsTremorPipeline` cross-check against `MockSensorSuite` (`FIT` vs `UNFIT_TREMOR` vs `UNCERTAIN`).
