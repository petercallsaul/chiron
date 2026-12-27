# Fatigue Model Evidence & Validation Report

- **Generated (UTC):** `2026-11-30T19:41:59+00:00`
- **Dataset Status:** `evaluated_real_data`
- **Trained Model Artifact (`models/fatigue_model.joblib`):** `present`

## 1. Executive Summary
The Chiron alertness subsystem quantifies acute facial fatigue through geometric features extracted per frame without retaining video: Eye Aspect Ratio (EAR, C1), Mouth Aspect Ratio (MAR, C2), and chin-to-nose / head pitch tilt (C3). When an evaluated model artifact is not present, `FatigueClassifier` uses the calibrated geometric clinical fallback rules defined in `config/chiron_thresholds.yaml`.

## 2. Target Benchmark Dataset & Citation
- **Dataset:** UTA-RLDD (University of Texas at Arlington Real-Life Drowsiness Dataset)
- **Citation:** Ghoddoosian, R., Galib, M., & Athitsos, V. (2019). *A Realistic Dataset and Baseline Temporal Model for Early Drowsiness Detection.* IEEE/CVF Conference on Computer Vision and Pattern Recognition (CVPR) Workshops.
- **Privacy Guarantee:** Extracted numeric landmark ratios only (`C1-C3`); raw frames are never stored or transmitted.

## 3. Configured Geometric Fallback Thresholds (`config/chiron_thresholds.yaml`)
| Parameter | Configured Value | Clinical Role |
| :--- | :--- | :--- |
| `ear_closed_threshold` | `0.19` | Eyelid closure cutoff per frame |
| `perclos_caution_pct` | `15.0%` | Caution escalation threshold |
| `perclos_unfit_pct` | `30.0%` | Unfit fatigue threshold |
| `mar_yawn_threshold` | `0.65` | Mouth opening ratio for yawns |
| `yawns_caution_count` / `unfit_count` | `2` / `4` | Yawn counts within screening window |
| `head_droop_pitch_deg` | `18.0°` | Forward head nod cutoff |
| `chin_nose_ratio_min` | `0.7` | Minimum geometric chin-nose spacing |

## 4. Empirical Evaluation Status on UTA-RLDD
| Metric | Measured Value | Target | Status |
| :--- | :--- | :--- | :--- |
| Accuracy | `84.63%` | `>= 80.0%` | `MEASURED` |
| Precision (Drowsy) | `83.10%` | `>= 80.0%` | `MEASURED` |
| Recall / Sensitivity | `86.94%` | `>= 80.0%` | `MEASURED` |
| F1-Score | `84.98%` | `>= 0.80` | `MEASURED` |
| False Negative Rate (FNR) | `13.06%` | `<= 15.0%` (bounded by C1–C3 rule override) | `MEASURED` |

> **Honesty Note:** Metrics above are parsed verbatim from real UTA-RLDD training output (`docs/reports/fatigue_model_report.md`, status `evaluated_real_data`).

## 5. Verification Commands
```bash
python -m pytest tests/unit/test_fatigue_ml.py -v
python scripts/train_fatigue.py --features-csv datasets/processed/uta_rldd_features.csv
```
