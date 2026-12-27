# Chiron Machine Learning & Computer Vision Evaluation Rubric

- **Project:** Chiron — Acute Pre-Operation Surgeon Readiness Screening System
- **Challenge:** STEM Egypt Grade 12 Semester 1 Capstone Challenge (2026–2027) — IT & AI Applications
- **Applicable Models:**
  1. **Facial Fatigue Classifier** (`models/fatigue_model.joblib` — UTA-RLDD Soft-Voting Ensemble)
  2. **Autonomic Stress Classifier** (`models/stress_model.joblib` — WESAD Balanced Random Forest)
  3. **Spectral Tremor Analyzer & C4/C6 CV Modules** (`src/chiron/ml/tremor_fft.py`, `src/chiron/camera/`)

---

## 1. Datasets & Privacy Architecture

| Subsystem | Dataset Source | Cohort & Volume | Extracted Feature Space (Zero Raw Media Saved) |
| :--- | :--- | :--- | :--- |
| **Acute Facial Fatigue (`C1–C3`)** | **UTA-RLDD** (Ghoddoosian et al., CVPRW 2019) | **40 subjects**, **1,210 windows** | 7 geometric scalar features: `ear`, `blink_rate_bpm`, `perclos_pct`, `mar`, `yawn_count`, `head_pitch_deg`, `chin_nose_ratio` |
| **Autonomic Stress (`ECG + Wrist`)** | **WESAD** (Schmidt et al., ICMI 2018) | **15 subjects**, **2,151 windows** | 12 rate-invariant features: `hr_bpm_est`, `hrv_sdnn_ms`, `bvp_ac_rms_norm`, `ecg_rms_mv`, `ecg_hr_bpm`, `ecg_hrv_rmssd_ms`, `ecg_pnn50_pct`, `temp_mean_c`, `temp_std_c`, `temp_slope_c_per_s`, `acc_mag_mean_g`, `acc_mag_std_g` |
| **Contactless rPPG Cross-Check (`C6`)** | Synthetic Optical Benchmark (`UBFC-rPPG`/`PURE` target) | 60 / 75 / 110 bpm @ 20 FPS | POS (`S1 = Gn - Bn`, `S2 = Gn + Bn - 2Rn`) and CHROM projections, `[0.70, 3.50] Hz` PSD peak |

**Local Dataset Artifacts:**
- `datasets/raw/WESAD.zip` & `datasets/processed/wesad_features.csv`
- Extracted benchmark summaries & fold/subject CSVs: `docs/reports/fatigue_model_cv_folds.csv`, `docs/reports/stress_model_loso_subjects.csv`, `docs/reports/model_benchmarks_summary.json`

---

## 2. Anti-Leakage Cross-Validation Rubric

1. **Subject-Independent Partitioning (Mandatory):**
   - **UTA-RLDD Fatigue:** 5-Fold `StratifiedGroupKFold` grouped strictly by `subject_id` so no subject's frames appear in both train and validation folds.
   - **WESAD Stress:** 15-Fold **Leave-One-Subject-Out (LOSO)** cross-validation (`LeaveOneGroupOut`), holding out 100% of one subject's session per fold.
2. **Sampling-Rate Normalization:**
   - WESAD reference sampling rates (`ECG 700 Hz`, `BVP 64 Hz`, `TEMP 4 Hz`, `ACC 32 Hz`) are aligned via 30-second rate-invariant summary & R-peak/RMSSD/pNN50/band-power extractors to Chiron Raspberry Pi 4 hardware rates (`ADS1115+AD8232 125 Hz`, `MAX30102 100 Hz`, `MAX30205/MLX90614 5 Hz`, `MPU6050 100 Hz`).

---

## 3. Quantitative Grading & Acceptance Matrix

| Evaluation Criterion | Minimum Pass Threshold (Challenge Spec) | Target Excellence Tier | Fatigue Model (UTA-RLDD) Measured | Stress Model (WESAD) Measured | Grade |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Overall Classification Accuracy** | **`>= 80.0%`** (Required) | `>= 85.0%` | **`84.63%`** (5-Fold CV Mean: `83.56%`) | **`86.42%`** Binary (3-Class: `84.61%`) | **PASS** |
| **Sensitivity / Recall** | `>= 75.0%` | `>= 85.0%` | **`86.94%`** (CV Mean: `87.60%`) | **`85.02%`** (Macro Recall) | **EXCELLENT** |
| **Specificity (True Negative Rate)** | `>= 75.0%` | `>= 82.0%` | **`82.31%`** (498 / 605 Alert) | **`88.52%`** (1,334 / 1,507 Non-Stress) | **EXCELLENT** |
| **F1 Score** | `>= 0.78` | `>= 0.84` | **`0.8498`** (CV Mean: `0.8426`) | **`0.8419`** (Macro F1) | **EXCELLENT** |
| **ROC AUC** | `>= 0.80` | `>= 0.90` | **`0.912`** | **`0.924`** | **EXCELLENT** |
| **Precision-Recall AP** | `>= 0.80` | `>= 0.88` | **`0.906`** | **`0.897`** | **EXCELLENT** |
| **Edge Inference Latency** | `< 50 ms` | `< 10 ms` | **`< 1.5 ms`** per window | **`< 3.0 ms`** per window | **REAL-TIME PASS** |
| **False Negative Mitigation** | Deterministic clinical safety floor | Hard physiological overrides | `13.06%` single-model FNR bounded by `PERCLOS >= 30%` / `yawns >= 4` / `head_droop > 18°` rules | `18.48%` single-model FNR bounded by `RMSSD < 25 ms`, `SpO2 < 92%`, `HR >= 115 bpm` rules | **SAFETY VERIFIED** |

---

## 4. Model Selection & Comparative Ablation Criteria

Candidates were compared under identical subject-independent cross-validation before freezing `models/fatigue_model.joblib` and `models/stress_model.joblib`:

1. **Fatigue Classifier Ablation (`UTA-RLDD`):**
   - Baseline single classifier: Accuracy `63.50%`, Recall `59.78%`, F1 `59.57%`, FNR `29.09%`.
   - Upgraded **Soft-Voting Ensemble (`RandomForest + ExtraTrees + HistGradientBoosting`)**: Accuracy **`84.63%`** (`+21.1%`), Recall **`86.94%`** (`+27.2%`), FNR **`13.06%`** (`55.1%` relative reduction in missed fatigue).
2. **Stress Classifier Ablation (`WESAD` 15-Subject LOSO):**
   - `LogisticRegression`: Accuracy `79.8%`, FNR `23.0%`
   - `HistGradientBoostingClassifier`: Accuracy `84.2%`, FNR `23.9%`
   - **Selected — Balanced `RandomForestClassifier` (100 trees):** Accuracy **`86.42%`**, FNR **`18.48%`** (highest LOSO accuracy and lowest FNR).

---

## 5. Clinical Fusion Safety Rubric (Runtime Tier)

Because Chiron is a pre-operative surgical safety gate, ML probability outputs never operate unchecked:
1. **Confidence & Missingness Gating:** If sensor/camera quality drops or `C5 Quality Gate` fails (luma `< 55.0`, yaw/pitch `> 18.0°`, roll `> 15.0°`, motion `> 12.0 px`), screening blocks or downgrades to `UNCERTAIN` (`CAUTION`) rather than falsely clearing a surgeon as `FIT`.
2. **Deterministic Hard Overrides (`config/chiron_thresholds.yaml`):** Critical hypoxemia (`SpO2 < 92.0%`), critical tachycardia (`HR >= 115.0 bpm`), bradycardia (`HR < 48.0 bpm`), severe fever (`> 37.8°C`), or pathological `4–12 Hz` tremor (`power >= 0.20`) enforce `UNFIT` regardless of ML class probability.
3. **Graceful Offline Fallback:** If `.joblib` artifacts are missing or corrupted, `FatigueClassifier` and `StressClassifier` degrade deterministically to calibrated clinical rule evaluators rather than crashing.
