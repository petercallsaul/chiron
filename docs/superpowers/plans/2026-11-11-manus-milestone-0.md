# Chiron Milestone 0 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans (or subagent-driven-development) with `antigravity-orchestrator-worker` module batching and TDD (`superpowers:test-driven-development`). Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Bootstrap the `d:\Cap` Chiron repository with the orchestrator pipeline, canonical identifier registry, centralized YAML thresholds, core data schemas + SQLite offline queue, mock sensor/camera interfaces, FastAPI/WebSocket local sidecar, and native Electron + React desktop shell skeleton.

**Architecture:** A local Python 3.11 engine (`chiron`) exposes REST and WebSocket telemetry on `127.0.0.1:8765`, backed by deterministic `MockSensorSuite` and `MockCamera` behind `SensorInterface` and `CameraInterface` ABCs. An Electron + React 18 TypeScript desktop application manages the Python sidecar lifecycle and renders unified Screening Kiosk and Supervisor Command Center modes natively on Windows and Raspberry Pi 4 ARM64.

**Tech Stack:** Python 3.11, Pydantic v2, PyYAML, FastAPI, Uvicorn, WebSockets, NumPy, SciPy, pytest, Ruff, Node 22, Electron, React 18, TypeScript, Vite, Vitest.

**Spec:** Approved `implementation_plan.md` artifact (2026-11-11).

## Global Constraints

- No raw video is ever stored; only extracted numeric features and decision logs are persisted.
- All thresholds and fusion weights live exclusively in `config/chiron_thresholds.yaml`.
- All hardware tests must be decorated with `@pytest.mark.hardware` so PC verification runs with `pytest -m "not hardware"`.
- Every module gets a plain-English high-school explanation + judge Q&A in `docs/modules/<module>.md`.
- Hardware kit locked to Raspberry Pi 4 `I2C1` (`GPIO 2` SDA / `GPIO 3` SCL): `MPU6050` (`0x68`), `MAX30102` (`0x57`), `ADS1115`+GSR (`0x48`), `MAX30205` (`0x49`).
- Secrets belong only in `.env` (gitignored); never commit credentials.

## Review Focus

- Missing or malformed `config/chiron_thresholds.yaml` or `calibration_offsets.json` must raise explicit `ConfigError` rather than silently falling back to magic defaults.
- SQLite `OfflineSyncQueue` must persist across process restarts and avoid duplicate or partial writes when concurrent telemetry/session completions occur.
- `MockSensorSuite` and `MockCamera` profiles (`fit`, `caution_fatigue`, `unfit_tremor`, `unfit_vitals`, `uncertain`) must deterministically vary output readings when the active scenario changes.
- FastAPI `/ws/telemetry` must cleanly handle client disconnects and shut down background simulation loops without leaking tasks.
- Electron sidecar supervisor must cleanly terminate the spawned Python child process on app quit (Windows and Linux ARM64) so no orphan Python process remains bound to port `8765`.

---

### Task M0.1: Workspace Scaffolding, Configs & Canonical Registry

**Files:**
- Create: `.gitignore`, `.env.example`, `pyproject.toml`, `requirements.txt`
- Create: `config/chiron_thresholds.yaml`, `config/hardware_pins.yaml`, `config/calibration_offsets.json`
- Create: `docs/canonical_identifiers.md`
- Create: `.antigravity/queue/pending_task.json` (task audit log)

- [ ] Write all Task M0.1 configuration, dependency, and canonical identifier registry files.
- [ ] Install Python 3.11 dependencies into `.venv` via `uv pip install`.
- [ ] Verify `.venv\Scripts\python.exe -m pytest --version` and `ruff --version`.

### Task M0.2: `chiron.core` Schemas, Config Loader & Offline Sync Queue

**Files:**
- Create: `src/chiron/__init__.py`, `src/chiron/core/__init__.py`, `src/chiron/core/schemas.py`, `src/chiron/core/config_loader.py`, `src/chiron/core/sync_queue.py`
- Create: `tests/conftest.py`, `tests/unit/test_core_schemas.py`, `tests/unit/test_config_loader.py`, `tests/unit/test_sync_queue.py`
- Create: `docs/modules/core.md`

- [ ] Write failing tests for DTO invariants, YAML/JSON config validation (including missing/invalid config error), and SQLite `OfflineSyncQueue` persistence/retry/sync marking.
- [ ] Run `pytest tests/unit/test_core_schemas.py tests/unit/test_config_loader.py tests/unit/test_sync_queue.py` and confirm RED.
- [ ] Implement `schemas.py`, `config_loader.py`, and `sync_queue.py` cleanly.
- [ ] Run tests and confirm GREEN, then write `docs/modules/core.md`.

### Task M0.3: Mock Hardware Interfaces (`chiron.sensors` & `chiron.camera`)

**Files:**
- Create: `src/chiron/sensors/__init__.py`, `src/chiron/sensors/interfaces.py`, `src/chiron/sensors/mock_sensors.py`
- Create: `src/chiron/camera/__init__.py`, `src/chiron/camera/interfaces.py`, `src/chiron/camera/mock_camera.py`
- Create: `tests/unit/test_mock_sensors.py`, `tests/unit/test_mock_camera.py`
- Create: `docs/modules/mock_hardware.md`

- [ ] Write failing tests checking `SensorInterface` / `CameraInterface` contracts, profile switching (`fit`, `caution_fatigue`, `unfit_tremor`, `unfit_vitals`, `uncertain`), calibration offset application, and synthetic camera defect profiles (`dark`, `no_face`, `tilted`).
- [ ] Confirm RED.
- [ ] Implement `interfaces.py` and mock implementations.
- [ ] Confirm GREEN and write `docs/modules/mock_hardware.md`.

### Task M0.4: Local Sidecar API (`chiron.api`)

**Files:**
- Create: `src/chiron/api/__init__.py`, `src/chiron/api/server.py`, `src/chiron/api/__main__.py`
- Create: `tests/integration/test_api_server.py`
- Create: `docs/modules/api_sidecar.md`

- [ ] Write failing FastAPI TestClient & WebSocket tests for `/api/v1/health`, `/api/v1/config`, `/api/v1/session/start`, `/api/v1/session/consent`, `/api/v1/session/abort`, `/api/v1/mock/profile`, and `/ws/telemetry`.
- [ ] Confirm RED.
- [ ] Implement `create_app()` and CLI runner.
- [ ] Confirm GREEN and write `docs/modules/api_sidecar.md`.

### Task M0.5: Electron + React 18 Native Desktop App (`desktop/`)

**Files:**
- Create: `desktop/package.json`, `desktop/tsconfig.json`, `desktop/tsconfig.node.json`, `desktop/vite.config.ts`, `desktop/vitest.config.ts`, `desktop/index.html`
- Create: `desktop/electron/main.ts`, `desktop/electron/preload.ts`, `desktop/electron/sidecar.ts`
- Create: `desktop/src/main.tsx`, `desktop/src/App.tsx`, `desktop/src/styles/theme.css`, `desktop/src/types/chiron.ts`, `desktop/src/services/engineClient.ts`, `desktop/src/components/StatusShell.tsx`, `desktop/src/App.test.tsx`
- Create: `docs/modules/desktop_shell.md`

- [ ] Write failing Vitest + Testing Library tests for mode switching (`KioskMode` vs `DashboardMode`), engine health badge, and mock profile selector behavior.
- [ ] Confirm RED, implement Electron sidecar manager + React clinical UI, install npm deps, run `npx tsc --noEmit` and `npm test`, confirm GREEN, and write `docs/modules/desktop_shell.md`.
