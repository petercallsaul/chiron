# Measurable Requirements Verification Matrix

- **Generated (UTC):** `2026-11-30T19:41:59+00:00`

## 1. Executive Summary
This audit maps Chiron's core engineering and clinical-safety requirements directly to configuration targets, automated test suites, and verified execution status (distinguishing measured host software/ML benchmarks from `pending_real_data` UBFC/PURE video benchmarks and `pending_hardware_run` Raspberry Pi 4 physical measurements).

## 2. Requirements Audit Table
| ID | Engineering Requirement | Config / Spec Target | Automated Suite | Observed / Current Status | Audit Status |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **REQ-1** | **Screening Protocol Duration** | Complete assessment `<= 90.0 s` | `tests/integration/test_screening_flow.py` | `80 s` fixed windows; mock flow verified (`1.0x` hardware: `pending_hardware_run`) | **CONFIG & FLOW VERIFIED** (`1.0x`: `pending_hardware_run`) |
| **REQ-2** | **Tremor Frequency Resolution** | `4-12 Hz` band, `<= 0.5 Hz` resolution | `tests/unit/test_tremor_fft.py` | DFT `fs/N = 100/2000 = 0.05 Hz` (test fixtures verified) | **VERIFIED (PASS)** |
| **REQ-3** | **Fatigue Classifier Accuracy & Safety** | Accuracy `>= 80.0%` on **UTA-RLDD** + C1–C3 safety rules | `tests/unit/test_fatigue_ml.py` | Real UTA-RLDD 5-fold CV Accuracy `84.63%`, FNR `13.06%` (+ deterministic PERCLOS/EAR guard) | **VERIFIED (`>= 80%` PASS)** |
| **REQ-4** | **Stress Classifier Accuracy & Safety** | Accuracy `>= 80.0%` on **WESAD** LOSO + HRV/SpO2 safety rules | `tests/unit/test_stress_ml.py` | Real WESAD 15-subject LOSO Accuracy `86.42% (0.8642)`, FNR `18.48% (0.1848)` (+ deterministic HRV/SpO2 guard) | **VERIFIED (`>= 80%` PASS)** |
| **REQ-5** | **C5 Environmental Quality Gate** | Luma `>= 55.0`, yaw/pitch `<= 18.0°`, roll `<= 15.0°`, motion `<= 12.0 px` | `tests/unit/test_quality_gate.py`, `tests/integration/test_scenario_suite.py` | Blocks assessment until defect cleared (`stage=QUALITY_GATE`, `passed=False`) | **VERIFIED (PASS)** |
| **REQ-6** | **Offline Data Resilience** | `100%` SQLite retention across network dropouts | `tests/unit/test_sync_queue.py` | Live `OfflineSyncQueue` median `4.947 ms`; 0% loss verified in unit tests | **VERIFIED (PASS)** |
| **REQ-7** | **Low-Voltage Power & I2C Bus** | `<= 5.0V / 15W`, I2C bus `1` (`3.3V`) | `config/hardware_pins.yaml`, `tests/unit/test_pi_hardware_scripts.py` | Pinout & addresses audited (`0x68`, `0x57`, `0x48`, `0x49`/`0x5A`); physical Pi 4 power/bus test = `pending_hardware_run` | **CONFIG AUDITED** (`pending_hardware_run`) |
| **REQ-8** | **Non-blocking rPPG Cross-check** | Margin `±12.0 bpm`; safe off by default | `tests/unit/test_rppg.py`, `tests/integration/test_scenario_suite.py` | Disagreement flags `UNCERTAIN`; sub-8 Hz rejected; UBFC/PURE = `pending_real_data` | **CODE VERIFIED** (`pending_real_data`) |

## 3. Clinical Safety Invariants
1. **Fail-Safe Uncertainty:** Missing hardware quality or rPPG/wristband HR disagreement exceeding `±12.0 bpm` degrades status cleanly to `UNCERTAIN` / `CAUTION`.
2. **Hard Clinical Override:** Critical hypoxemia (`SpO2 < 92.0%`) or critical tachycardia (`HR >= 115.0 bpm`) enforces `UNFIT` deterministically regardless of ML probabilities.
3. **Zero Raw Biometric Persistence:** Neither raw facial video nor full raw waveform streams are persisted to SQLite, JSONL logs, or Cloud Firestore.

## 4. Full Verification Command
```bash
python -m pytest -m "not hardware" -v
```
