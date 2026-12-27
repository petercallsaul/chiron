# Module Guide: `chiron.core` (Schemas, Config Validation & Offline Queue)

## What It Does
`chiron.core` is the backbone of **Chiron**. It defines:
1. **Standard Data Shapes (`schemas.py`)**: Every sensor reading, camera quality check, tremor measurement, and final Fit/Caution/Unfit report uses strict data templates (`Pydantic` models) so the Python sensors, AI models, and React desktop app speak the exact same language.
2. **Centralized Rulebook (`config_loader.py`)**: All medical screening thresholds, pin mappings, and calibration offsets are loaded from one YAML file (`config/chiron_thresholds.yaml`) and validated at startup.
3. **Offline Safety Box (`sync_queue.py`)**: Even if hospital Wi-Fi drops, every finished screening result is saved safely in a local SQLite database (`OfflineSyncQueue`) and waits until cloud sync succeeds.

## Why It Exists
If a threshold were hidden inside Python code in one place and hardcoded differently in the UI, the screening decision could become inconsistent. Putting every threshold into one validated YAML file guarantees judges and hospital engineers can inspect or tune every cutoff in one place. And if a file is missing or broken, `ConfigError` stops startup loudly instead of guessing unsafe defaults.

## Key Formulas & Rules
- **Fusion Weight Invariant:**
  $$w_{\text{fatigue}} + w_{\text{stress}} + w_{\text{vitals}} + w_{\text{tremor}} = 1.0 \quad (\pm 10^{-6})$$
  Default weights: `fatigue = 0.30`, `stress = 0.20`, `vitals = 0.25`, `tremor = 0.25`.
- **Total Screening Budget:** `assessment.max_duration_sec <= 90` seconds (`30 s` baseline + `20 s` tremor + `30 s` alertness + `<=10 s` consent/gate).
- **Idempotent Sync Queue:** `INSERT OR IGNORE` keyed by `session_id` prevents duplicate cloud logs even if a network retry happens twice.

## How It Is Tested
- `tests/unit/test_core_schemas.py`: Checks enum values, JSON round-trip serialization, and range limits (for example, rejecting scores outside `0.0–1.0`).
- `tests/unit/test_config_loader.py`: Verifies real YAML/JSON configs load properly, fusion weights summing to something other than `1.0` raise `ConfigError`, and calibration offsets save and reload identically.
- `tests/unit/test_sync_queue.py`: Saves results, closes and re-opens SQLite from disk, checks FIFO order, duplicate protection, and `mark_synced`.

## Likely Judge Questions & Answers
1. **Q: What happens if the Raspberry Pi loses Wi-Fi during a pre-op check?**  
   **A:** Screening runs 100% locally on the Pi using local Python models. `OfflineSyncQueue` stores the JSON result on disk in SQLite (`synced = 0`) and uploads it automatically once Wi-Fi returns.
2. **Q: How do you prevent silent configuration bugs?**  
   **A:** `load_thresholds_config` validates every number, range, and weight sum using Pydantic v2 and immediately raises `ConfigError` if anything is missing or sums to `!= 1.0`.
3. **Q: Do you store video in the local SQLite database?**  
   **A:** Never. `AssessmentResult` stores only numeric metrics, status flags, and plain-text reason strings.
