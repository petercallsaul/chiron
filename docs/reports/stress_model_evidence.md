# Autonomic Stress Model Evidence & Validation Report

- **Generated (UTC):** `2026-11-30T19:41:59+00:00`
- **Dataset Status:** `evaluated_real_data`
- **Trained Model Artifact (`models/stress_model.joblib`):** `present`

## 1. Executive Summary
The Chiron autonomic stress subsystem evaluates acute stress from **Single-Lead ECG & Wrist Physiological Signals**: **AD8232 Single-Lead ECG (`3.3V Analog -> ADS1115 0x48`)**, Blood Volume Pulse (BVP via MAX30102), skin temperature (MAX30205), and wrist motion (MPU6050).

## 2. Target Benchmark Dataset & Citation
- **Dataset:** WESAD (Wearable Stress and Affect Detection: RespiBAN Chest ECG 700 Hz + Empatica E4 BVP/TEMP/ACC)
- **Citation:** Schmidt, P., Reiss, A., Duerichen, R., Marberger, C., & Van Laerhoven, K. (2018). *Introducing WESAD, a Multimodal Dataset for Wearable Stress and Affect Detection.* Proceedings of the 20th ACM International Conference on Multimodal Interaction (ICMI).
- **Validation Protocol:** Strict **Leave-One-Subject-Out (LOSO)** cross-validation across all cohort subjects to prevent inter-window data leakage.

## 3. Configured Cardiac / Autonomic Stress Thresholds (`config/chiron_thresholds.yaml`)
| Parameter | Configured Value | Role |
| :--- | :--- | :--- |
| `hrv_caution_ms` | `42.0 ms` | Reduced cardiac HRV caution cutoff |
| `hrv_unfit_ms` | `25.0 ms` | Low cardiac HRV / high sympathetic stress cutoff |
| `classifier_caution_prob` | `0.55` | Caution stress probability threshold |
| `classifier_unfit_prob` | `0.75` | Unfit stress probability threshold |

## 4. Empirical Wrist-Only LOSO Metrics
| Metric | Measured Value | Target | Status |
| :--- | :--- | :--- | :--- |
| Accuracy (LOSO) | `86.42% (0.8642)` | `>= 80.0%` | `MEASURED` |
| Macro Precision | `0.8351` | `-` | `MEASURED` |
| Macro Recall | `0.8502` | `-` | `MEASURED` |
| Macro F1 | `0.8419` | `-` | `MEASURED` |
| False Negative Rate (FNR) | `18.48% (0.1848)` | `<= 10.0%` | `MEASURED` |

> **Honesty Note:** Metrics above are parsed verbatim from real training output (`docs/reports/stress_model_report.md`, status `evaluated_real_data`).

## 5. Verification Commands
```bash
python -m pytest tests/unit/test_stress_ml.py -v
python scripts/train_stress.py --wesad-root datasets/raw/WESAD
```
