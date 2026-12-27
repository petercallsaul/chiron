# MediaPipe Vision Assets, ML Readiness, Standalone Windows `.exe`, and Offline Pi Hardening Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Provision MediaPipe vision models and verify laptop webcam capture, implement WESAD `1B` model tuning and `2B` realistic mock wrist signals (preserving paused `WESAD.zip` on `D:`), package a self-contained offline-safe Windows `.exe` (`3A`), and harden `scripts/setup_raspberry_pi.sh`.

**Architecture:** Split read-only bundled assets (`resolve_resource_root()` supporting `CHIRON_RESOURCE_ROOT` -> PyInstaller `sys._MEIPASS` -> repo root) cleanly from writable runtime SQLite/logs/`userData` `.env` (`CHIRON_DB_PATH`), freeze the FastAPI/ML/MediaPipe sidecar via PyInstaller `--onedir` into `dist-sidecar/chiron-sidecar/`, and wrap it in Electron (`electron-builder` NSIS + Portable) while routing all caches/temp dirs to `D:\Cap\.build-cache\`.

**Tech Stack:** Python 3.11 (`uv`, FastAPI, MediaPipe 1.2.2 Tasks API, OpenCV, scikit-learn, SciPy, PyInstaller), Electron 33 + React 18 + Vite 6 + TypeScript + `electron-builder`, Bash (`setup_raspberry_pi.sh`), Vitest + pytest + Ruff.

**Spec:** [docs/superpowers/specs/2026-11-11-local-deployment-ml-packaging-design.md](file:///d:/Cap/docs/superpowers/specs/2026-11-11-local-deployment-ml-packaging-design.md)

## Global Constraints

- Protect `C:` drive (`~1.83 GB` free): ALL caches (`UV_CACHE_DIR`, `npm_config_cache`, `ELECTRON_BUILDER_CACHE`), `TEMP`, `TMP`, PyInstaller `workpath`/`distpath`, and installer outputs MUST target `D:` (`D:\Cap\.build-cache\` deleted after packaging).
- Preserve `d:\Cap\datasets\raw\WESAD.zip` (`28.3 MB` partial download) untouched for future `curl -C -` resume.
- Never write synthetic `.joblib` files into `models/`; keep `UTA-RLDD` and `WESAD` `pending_real_data` honest until real training runs.
- Never copy `manus-firebase-adminsdk.json` or `.env` into PyInstaller `datas` or Electron `extraResources`.
- Preserve Raspberry Pi 4 physical hardware tests (`tests/hardware/test_pi_camera.py`) as `pending_hardware_run` and keep `ruff` (`E, F, I, W, B`, max line length `100`) green.

## Review Focus

1. **PyInstaller hidden imports / native runtime DLLs:** Bundling `mediapipe 1.2.2`, `cv2`, `sklearn`, `scipy`, `uvicorn`, `firebase_admin` can fail at frozen runtime with missing submodules/binary plugins unless collected explicitly and verified by booting the compiled `chiron-sidecar.exe`. (Pinned by Task 6 live boot smoke test.)
2. **Read-only installation paths (`Program Files`):** Packaged Windows installers cannot write `chiron_local.db` or read `userData/.env` relative to `sys._MEIPASS`; `CHIRON_DB_PATH` and `resolved_db_path.parent / ".env"` must resolve relative `GOOGLE_APPLICATION_CREDENTIALS` cleanly. (Pinned by Task 2 unit tests + Task 7 unpacked `.exe` smoke test.)
3. **`C:` disk overflow during Electron/PyInstaller packaging:** Windows NSIS/winCodeSign/npm/pip caches default to `%LOCALAPPDATA%` / `%TEMP%` on `C:`. (Pinned by Task 6 & Task 7 `D:\Cap\.build-cache\` env routing + post-build `Get-PSDrive C` check.)
4. **`1B` WESAD LOSO candidate edge cases:** Synthetic/tiny datasets might cause a candidate classifier (`HistGradientBoostingClassifier` / `RandomForestClassifier`) or LOSO fold to encounter single-class splits or lack `predict_proba`; candidate scoring must safely support binary LOSO splits and `predict_proba`. (Pinned by Task 3 `test_stress_pipeline_1b_selects_candidate_when_baseline_misses_target`.)
5. **`2B` realistic mock wrist signals vs clinical verdicts:** Lowering `MockProfile.FIT` wrist temp to `33.5 °C` and adding subtle HRV/ACC micro-jitter in mock `bvp_proxy` must stay inside `[32.0, 37.4] °C` bounds and pass all 7 clinical scenarios without false `CAUTION`/`UNFIT`. (Pinned by Task 3 & Task 7 `run_scenarios.py` + `pytest` checks.)

---

### Task 1: MediaPipe Task Models & Live Laptop Webcam Diagnostic

**Files:**
- Create: `models/face_landmarker.task` (binary download, `3,758,596` bytes)
- Create: `models/hand_landmarker.task` (binary download, `7,819,105` bytes)
- Create: `scripts/verify_camera_live.py`
- Create: `tests/unit/test_verify_camera_live.py`

**Interfaces:**
- Produces: `probe_live_camera(camera_index: int = 0, duration_sec: float = 2.0, *, camera_factory=None, face_backend=None, hand_backend=None) -> dict[str, Any]` and `main(argv: list[str] | None = None) -> int` in `scripts/verify_camera_live.py`.

- [ ] **Step 1: Download official Google MediaPipe `.task` files into `d:\Cap\models\`**

Run PowerShell `curl.exe -fL` to download:
- `https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task` -> `d:\Cap\models\face_landmarker.task`
- `https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task` -> `d:\Cap\models\hand_landmarker.task`
Verify exact byte lengths match `3,758,596` and `7,819,105`.

- [ ] **Step 2: Write the failing unit test (`tests/unit/test_verify_camera_live.py`)**

```python
def test_probe_live_camera_reports_frames_and_landmark_status(tmp_path: Path):
    summary = probe_live_camera(
        duration_sec=0.2,
        camera_factory=lambda idx: _StubCamera(),
        face_backend=_StubFaceBackend(),
        hand_backend=_StubHandBackend(),
    )
    assert summary["camera_opened"] is True
    assert summary["frame_count"] >= 2
    assert summary["face_frames_detected"] >= 1
    assert summary["hand_frames_detected"] >= 1
    assert summary["mean_luma"] > 0.0
    assert summary["resolution"] == "640x480"
```

- [ ] **Step 3: Run test to verify it fails**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_verify_camera_live.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'verify_camera_live'`)

- [ ] **Step 4: Implement `scripts/verify_camera_live.py`**

Implement `probe_live_camera(...) -> dict[str, Any]` using `OpenCVCamera`, `MediaPipeFaceMeshBackend`, `MediaPipeHandsBackend`, and `evaluate_quality_gate` (cleanly closing camera and MediaPipe backends in `finally`), plus CLI `build_arg_parser()` & `main()` returning `0` when frames capture and MediaPipe backends execute without exception (`2` on camera/model error).

- [ ] **Step 5: Run unit test + live laptop webcam probe (`HP Full-HD Camera`)**

Run:
- `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_verify_camera_live.py -v` -> PASS
- `d:\Cap\.venv\Scripts\python.exe scripts/verify_camera_live.py --camera-index 0 --duration-sec 2.5`
Observe real resolution, measured FPS, mean frame luma, and MediaPipe FaceLandmarker + HandLandmarker inference status.

---

### Task 2: Frozen Resource Root & Writable `userData` `.env` Support (`3A` Python Foundation)

**Files:**
- Create: `src/chiron/core/paths.py`
- Modify: `src/chiron/api/server.py:90-145`
- Modify: `src/chiron/camera/face_metrics.py:168-186`
- Modify: `src/chiron/camera/hands_tremor.py:94-112`
- Modify: `src/chiron/ml/fatigue_inference.py:30-46`
- Modify: `src/chiron/ml/stress_inference.py:39-54`
- Modify: `src/chiron/sensors/calibration.py:139-150`
- Test: `tests/unit/test_paths_and_env.py`

**Interfaces:**
- Produces: `resolve_resource_root() -> Path` and `load_runtime_dotenv(candidate_dirs: Sequence[Path]) -> Path | None` in `src/chiron/core/paths.py`.
- Consumes: `server.py`, `face_metrics.py`, `hands_tremor.py`, `fatigue_inference.py`, `stress_inference.py`, `calibration.py` call `resolve_resource_root()`.

- [ ] **Step 1: Write failing unit tests (`tests/unit/test_paths_and_env.py`)**

```python
def test_resolve_resource_root_prefers_env_then_meipass_then_repo(monkeypatch, tmp_path: Path):
    ...
    monkeypatch.setenv("CHIRON_RESOURCE_ROOT", str(tmp_path))
    assert resolve_resource_root() == tmp_path.resolve()

    monkeypatch.delenv("CHIRON_RESOURCE_ROOT")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path / "meipass"), raising=False)
    (tmp_path / "meipass").mkdir()
    assert resolve_resource_root() == (tmp_path / "meipass").resolve()

def test_load_runtime_dotenv_prefers_db_parent_and_resolves_relative_creds(monkeypatch, tmp_path: Path):
    user_dir = tmp_path / "userData"
    res_dir = tmp_path / "resources"
    user_dir.mkdir(); res_dir.mkdir()
    key_file = user_dir / "sa.json"
    key_file.write_text("{}", encoding="utf-8")
    (user_dir / ".env").write_text("GOOGLE_APPLICATION_CREDENTIALS=sa.json\n", encoding="utf-8")
    (res_dir / ".env").write_text("GOOGLE_APPLICATION_CREDENTIALS=wrong.json\n", encoding="utf-8")
    ...
    loaded_from = load_runtime_dotenv([user_dir, res_dir])
    assert loaded_from == user_dir
    assert Path(os.environ["GOOGLE_APPLICATION_CREDENTIALS"]) == key_file
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_paths_and_env.py -v`
Expected: FAIL (`ModuleNotFoundError: No module named 'chiron.core.paths'`)

- [ ] **Step 3: Implement `src/chiron/core/paths.py` and wire into all 6 callers**

- `resolve_resource_root()`: returns `CHIRON_RESOURCE_ROOT` (if non-empty & exists) -> `Path(sys._MEIPASS)` (if `sys.frozen` & `_MEIPASS`) -> repo root (`Path(__file__).resolve().parents[3]`).
- `load_runtime_dotenv(candidate_dirs: Sequence[Path]) -> Path | None`: loads `.env` from the first directory containing `.env`, resolves relative `GOOGLE_APPLICATION_CREDENTIALS` against that directory if present.
- Update `server.py` `create_app` to use `resolve_resource_root()`, compute `resolved_db_path` first (or resolve `CHIRON_DB_PATH`), then run `load_runtime_dotenv([resolved_db_path.parent, resource_root])` outside `PYTEST_CURRENT_TEST`. Update `face_metrics.py`, `hands_tremor.py`, `fatigue_inference.py`, `stress_inference.py`, and `calibration.py` default root lookups to call `resolve_resource_root()`.

- [ ] **Step 4: Run tests**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_paths_and_env.py tests/integration/test_api_server.py -v`
Expected: PASS

---

### Task 3: `1B` WESAD Candidate Tuning & `2B` Realistic Mock Physiology

**Files:**
- Modify: `src/chiron/ml/stress_pipeline.py:238-316`
- Modify: `scripts/train_stress.py:20-150`
- Modify: `src/chiron/sensors/mock_sensors.py:24-70`
- Modify: `src/chiron/api/screening_runner.py:212-230`
- Modify: `tests/unit/test_stress_ml.py`
- Modify: `tests/integration/test_screening_flow.py`

**Interfaces:**
- Produces: `train_stress_classifier(..., *, target_accuracy: float = 0.80, target_fnr: float = 0.10, tune_if_below_target: bool = True) -> tuple[dict[str, Any], ClassificationEvaluationReport]` preserving backwards-compatible defaults, storing `"estimator_name"` in bundle/notes.

- [ ] **Step 1: Write failing tests in `tests/unit/test_stress_ml.py` and `tests/integration/test_screening_flow.py`**

In `tests/unit/test_stress_ml.py`:
```python
def test_stress_pipeline_1b_selects_candidate_when_baseline_misses_target(tmp_path: Path):
    # Non-linear stress interaction (e.g. high EDA OR high HR+low HRV XOR-like band)
    # where linear LogisticRegression underperforms tree/boosting under LeaveOneGroupOut
    ...
    bundle, report = train_stress_classifier(df, tune_if_below_target=True, target_accuracy=0.80, target_fnr=0.10)
    assert report.accuracy >= 0.80
    assert report.false_negative_rate <= 0.10
    assert bundle["estimator_name"] in {"LogisticRegression", "RandomForestClassifier", "HistGradientBoostingClassifier"}
```
In `tests/integration/test_screening_flow.py`: check that mock baseline passes realistic wrist skin temperature (`< 35.0 °C`, `>= 32.0 °C`) and non-zero HRV / subtle micro-motion when using mock sensors (`MockProfile.FIT` produces `hrv_sdnn_ms > 5.0` and `acc_mag_std_g > 0.0`).

- [ ] **Step 2: Run new tests to verify failure**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_stress_ml.py -k "1b" tests/integration/test_screening_flow.py -v`
Expected: FAIL

- [ ] **Step 3: Implement `1B` candidate search and `2B` mock physiology**

- In `src/chiron/ml/stress_pipeline.py`: extract `_evaluate_loso_candidate(estimator_factory, x_mat, y_vec, groups) -> tuple[np.ndarray, float, float]`; evaluate `LogisticRegression` first; if `tune_if_below_target` and (`accuracy < target_accuracy` or `fnr > target_fnr`), evaluate `RandomForestClassifier(n_estimators=200, class_weight="balanced", random_state=42)` and `HistGradientBoostingClassifier(max_depth=4, class_weight="balanced", random_state=42)` (picking highest `balanced_accuracy - 0.5 * fnr`, keeping whichever scores best including baseline!). Wire `--no-tune` / `--target-accuracy` / `--target-fnr` in `scripts/train_stress.py`.
- In `src/chiron/sensors/mock_sensors.py`: update `MockProfile.FIT` `skin_temp_c` from `36.4` -> `33.5` (matching peripheral wrist Empatica E4 physiology and safely within `[32.0, 37.4] °C` configured thresholds; adjust other profiles slightly or verify all profile bounds stay accurate).
- In `src/chiron/api/screening_runner.py`: extract `_synthesize_baseline_bvp_and_acc(avg_hr_bpm: float, *, is_mock: bool)` — when `is_mock` is true, inject deterministic seeded R-R beat-to-beat interval jitter (`sd ~ 40 ms` healthy HRV for normal HR or subtle physiological variation) in `bvp_proxy` and realistic `0.02 g` wrist micro-motion in `acc_g`.

- [ ] **Step 4: Run tests & `--smoke` checks**

Run:
- `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_stress_ml.py tests/unit/test_ml_cli.py tests/integration/test_screening_flow.py tests/integration/test_scenario_suite.py -v` -> PASS
- `d:\Cap\.venv\Scripts\python.exe scripts/train_stress.py --smoke` -> exit 0
- `d:\Cap\.venv\Scripts\python.exe scripts/train_fatigue.py --smoke` -> exit 0

---

### Task 4: Evidence Report Parser, `.gitignore`, and Dataset/Doc Updates

**Files:**
- Modify: `scripts/generate_evidence_reports.py:90-106,314-370,535-560`
- Modify: `tests/unit/test_evidence_generator.py`
- Modify: `.gitignore`
- Modify: `docs/datasets/WESAD_README.md`
- Modify: `docs/modules/desktop_shell.md`
- Modify: `docs/modules/hardware_and_pi.md`

**Interfaces:**
- Produces: `generate_all_reports(output_dir: Path, *, probe_cloud: bool = False, repo_root: Path | None = None) -> list[Path]` in `scripts/generate_evidence_reports.py`.

- [ ] **Step 1: Write failing tests in `tests/unit/test_evidence_generator.py`**

Add test cases verifying:
1. `generate_all_reports(..., repo_root=isolated_tmp_root)` stays `pending_real_data` when no `.joblib` exists even if repo `models/` changes later, and
2. When `evaluated_tmp_root` has `models/stress_model.joblib` + real metric lines in `docs/reports/stress_model_report.md`, `_build_stress_report` renders those real percentages (`evaluated_real_data`) rather than `pending_real_data`.

- [ ] **Step 2: Run test to verify failure**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_evidence_generator.py -v`
Expected: FAIL (`TypeError: generate_all_reports() got an unexpected keyword argument 'repo_root'`)

- [ ] **Step 3: Implement updates in `generate_evidence_reports.py`, `.gitignore`, and docs**

- Add `repo_root: Path | None = None` to `generate_all_reports`, parse real metrics table values from `stress_model_report.md` when status == `"evaluated_real_data"`.
- Add `.build-cache/`, `dist-sidecar/`, PyInstaller `build/` to `.gitignore`.
- Update `WESAD_README.md` (`curl.exe -C -` resume command & `1B` LOSO selection docs), `desktop_shell.md` (`3A` `%APPDATA%` DB/keys behavior & PyInstaller sidecar), and `hardware_and_pi.md` (`.task` provisioning + Pi kiosk command).

- [ ] **Step 4: Run tests**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_evidence_generator.py -v` -> PASS

---

### Task 5: Offline Raspberry Pi 4 `.task` Provisioning (`setup_raspberry_pi.sh`)

**Files:**
- Modify: `scripts/setup_raspberry_pi.sh:57-109`
- Modify: `tests/unit/test_pi_hardware_scripts.py`

- [ ] **Step 1: Add assertion in `tests/unit/test_pi_hardware_scripts.py`**

Verify `setup_raspberry_pi.sh` checks/downloads `models/face_landmarker.task` and `models/hand_landmarker.task` (gracefully warning without failing offline setup if `curl` cannot reach the internet).

- [ ] **Step 2: Run test to verify failure**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_pi_hardware_scripts.py -v` -> FAIL

- [ ] **Step 3: Update `scripts/setup_raspberry_pi.sh`**

Create `$CHIRON_DIR/models` and check/curl `face_landmarker.task` + `hand_landmarker.task` if absent (`|| echo "Warning: ..."`) before starting verification/service instructions.

- [ ] **Step 4: Run test**

Run: `d:\Cap\.venv\Scripts\python.exe -m pytest tests/unit/test_pi_hardware_scripts.py -v` -> PASS

---

### Task 6: PyInstaller Sidecar Freezer (`scripts/build_sidecar.py`)

**Files:**
- Create: `scripts/build_sidecar.py`
- Create: `tests/unit/test_build_sidecar.py`

**Interfaces:**
- Produces: `build_pyinstaller_args(...) -> list[str]` and CLI `main()` outputting `d:\Cap\dist-sidecar\chiron-sidecar\chiron-sidecar.exe`.

- [ ] **Step 1: Write unit test (`tests/unit/test_build_sidecar.py`) & run RED**

Test that `build_pyinstaller_args` sets `--onedir`, `--name chiron-sidecar`, `--distpath` & `--workpath` on `D:`, bundles `config/` and `models/`, includes `mediapipe`/`sklearn`/`uvicorn`/`fastapi`/`firebase_admin` collection flags, and does NOT include `.env` or `*firebase-adminsdk*.json`.

- [ ] **Step 2: Install `pyinstaller` via `uv pip` (`UV_CACHE_DIR=D:\Cap\.build-cache\uv`)**

Run: `$env:UV_CACHE_DIR='D:\Cap\.build-cache\uv'; $env:TEMP='D:\Cap\.build-cache\tmp'; $env:TMP='D:\Cap\.build-cache\tmp'; uv pip install --python d:\Cap\.venv\Scripts\python.exe pyinstaller`

- [ ] **Step 3: Implement `scripts/build_sidecar.py` & execute sidecar freeze**

Run `d:\Cap\.venv\Scripts\python.exe scripts/build_sidecar.py` -> outputs `d:\Cap\dist-sidecar\chiron-sidecar\chiron-sidecar.exe`.

- [ ] **Step 4: Smoke-test `chiron-sidecar.exe` live**

Spawn `d:\Cap\dist-sidecar\chiron-sidecar\chiron-sidecar.exe --mode mock --host 127.0.0.1 --port 18765 --db-path D:\Cap\.build-cache\smoke.db`, verify `Invoke-RestMethod http://127.0.0.1:18765/health` returns `status=ok`, and verify `config/` + `models/*.task` load with zero missing-DLL or `_MEIPASS` errors before cleanly stopping the process.

---

### Task 7: Electron `desktop/` Windows `.exe` Packaging (`3A`) & Full Multi-Stack Verification

**Files:**
- Modify: `desktop/electron/sidecar.ts`
- Modify: `desktop/electron/main.ts`
- Modify: `desktop/package.json`
- Modify: `desktop/src/App.test.tsx` (only if needed; keep clean)

- [ ] **Step 1: Update `desktop/electron/sidecar.ts`, `desktop/electron/main.ts`, and `desktop/package.json`**

- `PythonSidecarManager`: resolve packaged `path.join(process.resourcesPath, "sidecar", "chiron-sidecar.exe")` when present on Windows/packaged build, passing `--host`, `--port`, `--mode`, `--config-dir`, `--db-path`, plus `CHIRON_RESOURCE_ROOT` and `CHIRON_DB_PATH` in `env`; fall back to `.venv`/system Python in dev mode.
- `main.ts`: pass `resourceRoot: path.join(process.resourcesPath, "python")`, `configDir: path.join(process.resourcesPath, "python", "config")`, `dbPath: path.join(app.getPath("userData"), "chiron_local.db")` when `app.isPackaged` is true.
- `package.json`: install `electron-builder` into `devDependencies` (with `npm_config_cache=D:\Cap\.build-cache\npm`, `TEMP`/`TMP` on `D:\Cap\.build-cache\tmp`), update `extraResources` with `../models` -> `python/models` and `../dist-sidecar/chiron-sidecar` -> `sidecar`.

- [ ] **Step 2: Run TypeScript + Vitest + Package Windows `.exe` (`D:` caches)**

Run with `npm_config_cache`, `ELECTRON_BUILDER_CACHE`, `TEMP`, `TMP` set inside `D:\Cap\.build-cache\`:
`npx tsc --noEmit`, `npm test`, `npm run package:win` -> verify Setup `.exe` + Portable `.exe` in `d:\Cap\desktop\release\` and inspect `desktop/release/win-unpacked/` to confirm `manus-firebase-adminsdk.json` and `.env` are **NOT** present.

- [ ] **Step 3: Live Packaged App Smoke Test & Temp Build Cache Cleanup**

Launch `desktop/release/win-unpacked/Chiron Pre-Op Screening.exe`, poll `http://127.0.0.1:8765/health` (`200 OK`), terminate cleanly, confirm zero lingering `chiron-sidecar.exe` processes, delete temporary `D:\Cap\.build-cache\`, verify `d:\Cap\datasets\raw\WESAD.zip` (`28.3 MB`) is intact and `C:` free space remained healthy (`>= 1.5 GB`).

- [ ] **Step 4: Final Full Verification Across All Stacks (Post-Final-Edit)**

Run:
1. `ruff check src tests scripts`
2. `d:\Cap\.venv\Scripts\python.exe -m pytest -m "not hardware" -v`
3. `d:\Cap\.venv\Scripts\python.exe scripts/run_scenarios.py`
4. `d:\Cap\.venv\Scripts\python.exe scripts/generate_evidence_reports.py --probe-cloud`
5. `firebase/functions` `npm test`
6. `desktop` `npx tsc --noEmit` + `npm test`
