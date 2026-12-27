# Model Evaluation Report: UTA-RLDD Fatigue Classifier (Boosted)

- **Dataset:** UTA-RLDD (C1-C3 Geometric Features)
- **Dataset Status:** `real_dataset_boosted`
- **Model Architecture:** Soft-Voting Ensemble (RandomForest + ExtraTrees + HistGradientBoosting)
- **Cross-Validation Strategy:** StratifiedGroupKFold (5-fold, 40 subjects)
- **Subjects / Windows:** 40 subjects, 1210 windows

## Headline Metrics

| Metric | Value | Target | Status |
| :--- | ---: | ---: | :--- |
| **Accuracy** | **84.63%** | >= 80% | **PASSED** |
| **Precision (Drowsy)** | **83.10%** | >= 80% | **PASSED** |
| **Recall / Sensitivity** | **86.94%** | >= 80% | **PASSED** |
| **F1 Score** | **84.98%** | >= 0.80 | **PASSED** |
| **False Negative Rate (FNR)** | **13.06%** | Minimize | Lower is safer |

## Confusion Matrix
- True Alert: 498 correct, 107 false alarms
- True Drowsy: 526 detected, 79 missed
