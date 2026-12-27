# Model Evaluation Report: WESAD ECG + Wrist Binary Stress Classifier

- **Dataset:** WESAD (RespiBAN Chest ECG + Empatica E4 BVP/TEMP/ACC)
- **Dataset Status:** `real_dataset`
- **Cross-Validation Strategy:** LeaveOneGroupOut (15 subjects)
- **Subjects / Windows:** 15 subjects, 2151 windows
- **Evaluated At (UTC):** 2026-11-12T13:35:53.686089+00:00

## Headline Metrics

| Metric | Value | Target | Status |
| :--- | ---: | ---: | :--- |
| **Accuracy** | 86.42% (0.8642) | >= 80% (>= 85% target) | PASS (85%+) |
| **Macro Precision** | 0.8351 | - | - |
| **Macro Recall** | 0.8502 | - | - |
| **Macro F1** | 0.8419 | - | - |
| **False Negative Rate (FNR)** | 18.48% (0.1848) | Minimize | Lower is safer |

## Confusion Matrix (Rows = True Label, Columns = Predicted Label)

| True \ Pred | non_stress | stress |
| :--- | ---: | ---: |
| **non_stress** | 1334 | 173 |
| **stress** | 119 | 525 |

## Notes & Provenance

- WESAD Chest ECG (700 Hz) + E4 BVP/TEMP/ACC (64/4/32 Hz) aligned to Chiron AD8232 ECG (125 Hz) + wrist rates (100/5/100 Hz) via 30s rate-invariant features.
- Trained strictly on binary stress (label 2) vs non-stress (baseline 1 + amusement 3).
- Selected estimator: random_forest (LOSO comparison: logistic_regression(acc=79.8%, fnr=23.0%), random_forest(acc=86.4%, fnr=18.5%), hist_gradient_boosting(acc=84.2%, fnr=23.9%)).
