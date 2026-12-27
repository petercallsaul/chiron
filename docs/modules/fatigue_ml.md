# Fatigue Classifier & UTA-RLDD Pipeline (`fatigue_ml`)

## 1. What It Does
This module turns eye, blink, yawn, and head-pose measurements (C1–C3) into a clear fatigue risk score (`alert`, `low_vigilance`, or `drowsy` — or binary `alert` / `not_alert` if needed) so Chiron can catch surgeon drowsiness before surgery starts.

Because the public **UTA-RLDD** video dataset is ~111.3 GB, Chiron separates training into two steps:
1. **Google Colab / PC Offline Extractor** (`scripts/extract_uta_rldd_colab.py` + `notebooks/uta_rldd_colab_extractor.ipynb`): Reads videos at `5 fps`, splits them into `30 s` windows, computes 7 geometric C1–C3 numbers per window, and discards every video frame immediately.
2. **Small Pi Inference Wrapper** (`src/chiron/ml/fatigue_inference.py`): Loads the compact `.joblib` classifier (< 1 MB) on the Raspberry Pi 4 or Windows laptop and predicts fatigue status in milliseconds, falling back safely to explicit eye-alertness thresholds if no `.joblib` file is present yet.

---

## 2. Why It Matters
- **Surgical Safety:** A tired surgeon reacts slower and misses fine details. Screening catches acute drowsiness early.
- **Zero Video Privacy Risk:** Only 7 summary numbers per 30 s window are ever saved (`ear`, `blink_rate_bpm`, `perclos_pct`, `mar`, `yawn_count`, `head_pitch_deg`, `chin_nose_ratio`). Chiron **never** stores video and **never** runs facial emotion or identity recognition.
- **No Overfitting to Faces:** Cross-validation splits strictly by `subject_id` (`StratifiedGroupKFold` / `GroupKFold`), so a person in the training set is never tested against themselves.

---

## 3. Key Formulas & Thresholds

1. **7 Input Features (`FATIGUE_FEATURE_COLUMNS`):**
   - `ear` (Eye Aspect Ratio), `blink_rate_bpm`, `perclos_pct` (% frames with eye closed)
   - `mar` (Mouth Aspect Ratio), `yawn_count`
   - `head_pitch_deg` (forward head droop), `chin_nose_ratio`
2. **Classifier Architecture:**
   - `StandardScaler` -> `RandomForestClassifier(n_estimators=100, max_depth=6, class_weight='balanced', random_state=42)`
3. **Automatic Binary Fallback Rule:**
   - First evaluates 3-class subject-independent accuracy (`alert`, `low_vigilance`, `drowsy`).
   - If 3-class accuracy `< 0.80` (`min_three_class_accuracy`), automatically merges `low_vigilance (1)` and `drowsy (2)` into `not_alert (1)` vs `alert (0)` so screening reliability stays `>= 80%`.
4. **Safety False Negative Rate (`FNR`):**
   $$\text{FNR} = \frac{\text{True Non-Alert Windows Predicted as Alert}}{\text{Total True Non-Alert Windows}}$$
   Lower FNR means fewer dangerously drowsy cases slip through undetected.
5. **Heuristic Threshold Fallback (`FatigueClassifier` without `.joblib`):**
   - Checks `EyeAlertnessConfig` thresholds from `config/chiron_thresholds.yaml` (`perclos_unfit_pct`, `perclos_caution_pct`, `yawns_unfit_count`, `yawns_caution_count`, `head_pitch_unfit_deg`, `head_pitch_caution_deg`).

---

## 4. How It Is Tested
- **Unit & CLI Smoke Tests (`tests/unit/test_fatigue_ml.py`, `tests/unit/test_ml_cli.py`, `tests/unit/test_ml_evaluation.py`):**
  - Verifies UTA-RLDD filename label parsing (`0`, `5`, `10`), exact 7-feature column ordering, synthetic subject-grouped CV training, automatic switching to binary `alert/not_alert` when 3-class boundary is blurry, heuristic fallback without a `.joblib` file, and resume-safe video CSV extraction on a temporary test clip.
- **Real Dataset Evaluation:** Pending the user running `notebooks/uta_rldd_colab_extractor.ipynb` on Colab and `scripts/train_fatigue.py` locally (`dataset_status: pending_real_data` — zero synthetic numbers are ever claimed as real results).

---

## 5. Likely Judge Questions & Answers

**Q1: Why didn't you download all 111 GB of UTA-RLDD onto your laptop or Raspberry Pi?**  
A: Downloading 111.3 GB of raw video would waste storage and bandwidth and isn't needed for deployment. We run feature extraction inside Google Colab where Google Drive hosts the data, keep only the 7 geometric numbers per 30 s window (< 50 MB CSV), train on PC, and deploy only the tiny `.joblib` model on the Pi.

**Q2: How do you make sure the AI isn't memorizing specific people's faces?**  
A: Two protections work together: first, the model never sees pixels—only ratios like EAR and PERCLOS. Second, `StratifiedGroupKFold` / `GroupKFold` puts all windows from any given `subject_id` strictly in either train or test, never both.

**Q3: Why does the pipeline have a binary fallback (`alert` vs `not_alert`)?**  
A: In real-life drowsiness videos, "alert" vs "low vigilance" is much subtler than "alert" vs "not alert". For pre-op screening, flagging *anyone who is not fully alert* for a caution rest/re-check is safer and satisfies our `>= 80%` accuracy requirement reliably.

**Q4: What is the difference between accuracy and False Negative Rate, and which matters more here?**  
A: Accuracy counts overall correct predictions. False Negative Rate measures how often an *actually drowsy* person is wrongly passed as *alert*. In surgery screening, missing a drowsy surgeon is much riskier than asking a borderline surgeon to rest 15 minutes, so minimizing FNR is our top safety check.
