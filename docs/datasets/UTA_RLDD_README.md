# UTA-RLDD Dataset Documentation & Labeling Rubric

## Citation & License Respect

When referencing or reporting results on this dataset in reports, posters, or presentations, cite the official paper:

> **Ghoddoosian, R., Galib, M., & Athitsos, V. (2019).** *A Realistic Dataset and Baseline Temporal Model for Early Drowsiness Detection.* Proceedings of the IEEE/CVF Conference on Computer Vision and Pattern Recognition Workshops (CVPRW), pp. 178–187.

- **Scope restriction in Chiron:** Used **strictly** for ocular/facial-geometry fatigue detection (C1–C3: EAR, blink rate, PERCLOS, MAR, yawns, head pitch, chin-to-nose ratio). Chiron **never** uses facial images for emotion classification, stress estimation, or identity recognition, and **never** stores raw video frames.

---

## Dataset Overview

- **Subjects:** 60 healthy adult participants
- **Videos:** ~180 RGB videos (~30 hours total; 3 videos per participant recorded ~10 minutes each across self-selected realistic lighting/angles)
- **Full Raw Archive Size:** ~111.3 GB on Google Drive
- **Target Deployment Strategy (Option C + Option E):** Because ~111.3 GB exceeds local workstation constraints, `notebooks/uta_rldd_colab_extractor.ipynb` runs `scripts/extract_uta_rldd_colab.py` directly inside Google Colab against the user's Google Drive copy, extracts only 7 numerical C1–C3 window features at **5 fps / 30 s windows**, and produces a compact `< 50 MB` CSV (`datasets/processed/uta_rldd_features.csv`).

---

## Official Labeling Rubric

Original UTA-RLDD recordings are labeled via the **Karolinska Sleepiness Scale (KSS)** mapped into three official filename labels:

| Filename Stem | Official Class Label | ID (3-Class) | ID (Binary Fallback) | Physical / Clinical Interpretation |
| :--- | :--- | :---: | :---: | :--- |
| `0.mp4` / `0.*` | **Alert** (`alert`) | `0` | `0` (`alert`) | High vigilance, fast crisp blinks, minimal PERCLOS (< 10%), no yawns, upright posture |
| `5.mp4` / `5.*` | **Low Vigilance** (`low_vigilance`) | `1` | `1` (`not_alert`) | Transitional reduced alertness, slower blinks, moderate EAR drift |
| `10.mp4` / `10.*` | **Drowsy** (`drowsy`) | `2` | `1` (`not_alert`) | Heavy eyelid closure (high PERCLOS), yawning, head droop |

### Binary Fallback Rule (`>= 80%` Accuracy Guarantee)

1. `src/chiron/ml/fatigue_pipeline.py` trains and evaluates the **3-class** (`alert` / `low_vigilance` / `drowsy`) subject-independent classifier first (`GroupKFold` grouped strictly by `subject_id` so the same person never appears in both train and test folds).
2. If subject-independent 3-class accuracy is `< 80%` (`min_three_class_accuracy = 0.80`), the pipeline automatically merges classes `{1, 2}` into `not_alert` (`1`) vs `alert` (`0`), re-trains with balanced class weights, and reports both the 3-class and binary results honestly.

---

## How to Run on Real UTA-RLDD Data

1. Open `notebooks/uta_rldd_colab_extractor.ipynb` in Google Colab, mount Google Drive containing UTA-RLDD and your `Cap` folder, and run all cells (resume-safe).
2. Copy the downloaded `< 50 MB` file to `datasets/processed/uta_rldd_features.csv`.
3. Train locally on PC and generate the real report:

```powershell
d:\Cap\.venv\Scripts\python.exe scripts/train_fatigue.py --features-csv datasets/processed/uta_rldd_features.csv
```

Outputs:
- `models/fatigue_model.joblib`
- `docs/reports/fatigue_model_report.md`
