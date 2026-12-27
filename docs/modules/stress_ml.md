# Stress Classifier & WESAD ECG Transfer (`stress_ml`)

## 1. What It Does
This module predicts whether a surgeon is experiencing acute physiological stress (`stress` vs `non_stress`) using **Single-Lead ECG & Wrist Wearable Measurements**: AD8232 single-lead ECG (`mV` + beat-to-beat HRV), optical pulse waveform (`BVP/IR`), skin temperature (`TEMP`), and 3-axis acceleration (`ACC`).

It provides:
1. **WESAD Training Pipeline (`src/chiron/ml/stress_pipeline.py` & `scripts/train_stress.py`):** Extracts physical 30 s features from WESAD Chest ECG (`700 Hz`) + Empatica E4 `BVP/TEMP/ACC` archives and evaluates with Leave-One-Subject-Out (LOSO) cross-validation.
2. **On-Device Inference (`src/chiron/ml/stress_inference.py`):** Loads `models/stress_model.joblib` inside Chiron, outputs probability + plain-English reasons, and falls back to calibrated HRV thresholds (`hrv_caution_ms`, `hrv_unfit_ms`) if no trained file exists yet.

---

## 2. Why It Matters
- **Transfer Across Different Sensors:** WESAD was recorded using RespiBAN Chest ECG (`700 Hz`) + Empatica E4 (`64 / 4 / 32 Hz`), whereas Chiron uses Pi-compatible hardware (`MAX30102 100 Hz`, `AD8232 ECG + ADS1115 125 Hz`, `MAX30205 5 Hz`, `MPU6050 100 Hz`). Raw sample arrays cannot transfer directly across mismatched speeds.
- **Physical Time-Domain Features Solve the Mismatch:** Instead of raw sample counts, Chiron computes rate-invariant physical quantities (`bpm`, `ms`, `mV`, `%`, `°C`, `g`) so WESAD-trained weights transfer cleanly to Chiron AD8232 ECG + wrist readings.
- **Signal Alignment:** Matches single-lead bio-electric ECG (`mV` + QRS R-peak HRV) 1-to-1 between WESAD chest ECG and the Chiron AD8232 front-end (`3.3V`, `-40°C..+85°C`).

---

## 3. Key Formulas & Thresholds

1. **Label Mapping (`WESAD_LABEL_TO_BINARY`):**
   - `1` (Baseline) + `3` (Amusement) -> `0` (`non_stress`)
   - `2` (Acute TSST Stress) -> `1` (`stress`)
   - Windows must have `>= 80%` label purity (`min_label_purity = 0.80`) inside `{1, 2, 3}` to be kept.
2. **12 Rate-Invariant Features (`STRESS_FEATURE_COLUMNS`):**
   - **Pulse (`BVP`):** Dominant FFT heart-rate estimate (`hr_bpm_est` in `0.6–3.5 Hz`), normalized AC amplitude (`bvp_ac_rms_norm`), and beat-to-beat interval standard deviation (`hrv_sdnn_ms`).
   - **Single-Lead ECG (`AD8232` / `WESAD ECG`):** ECG AC RMS amplitude (`ecg_rms_mv`), QRS R-peak heart rate (`ecg_hr_bpm`), RMSSD beat-to-beat HRV (`ecg_hrv_rmssd_ms`), and percentage of successive RR gaps > 50 ms (`ecg_pnn50_pct`).
   - **Skin Temp (`TEMP`):** Mean (`temp_mean_c`), std (`temp_std_c`), linear slope (`temp_slope_c_per_s`).
   - **Wrist Motion (`ACC`):** Gravity magnitude $\sqrt{x^2 + y^2 + z^2}$ mean (`acc_mag_mean_g`, E4 counts divided by `64.0`) and std (`acc_mag_std_g`).
3. **Model & Cross-Validation:**
   - `StandardScaler` -> `LogisticRegression(C=1.0, class_weight='balanced', max_iter=1000, random_state=42)` evaluated by `LeaveOneGroupOut` across subjects.
4. **Decision Thresholds (`StressClassifier` & `chiron_thresholds.yaml`):**
   - Trained probability `>= 0.75` (`classifier_unfit_prob`) -> `FAIL` (`stress`)
   - Trained probability `>= 0.55` (`classifier_caution_prob`) -> `WARN` (`stress`)
   - Otherwise `OK` (`non_stress`).
   - Fallback without `.joblib`: `ecg_hrv_ms <= 25.0 ms` -> `FAIL`, `<= 42.0 ms` -> `WARN`.

---

## 4. How It Is Tested
- **Cross-Rate Invariance & LOSO Tests (`tests/unit/test_stress_ml.py`, `tests/unit/test_ml_cli.py`):**
  - Feeds the exact same physical `75 bpm` pulse + single-lead QRS train + `36.4 °C` temperature + `1 g` acceleration at WESAD rates (`64/700/4/32 Hz`) vs Chiron rates (`100/125/5/100 Hz`) and verifies extracted feature vectors match tightly.
  - Simulates 4 synthetic WESAD `S*/S*.pkl` subject archives and tests `load_wesad_dataset`, `LeaveOneGroupOut` training, `StressClassifier` `.joblib` inference, and heuristic AD8232 HRV fallback.
- **Real Dataset Evaluation:** Pending the user placing WESAD into `datasets/raw/WESAD/` and running `scripts/train_stress.py` (`dataset_status: pending_real_data`).

---

## 5. Likely Judge Questions & Answers

**Q1: How can a model trained on WESAD research sensors work on your custom Raspberry Pi AD8232 ECG + wrist kit?**  
A: We convert both devices into the same physical units over 30-second windows—beats per minute, QRS SDNN & RMSSD heart-rate variability in milliseconds, `pNN50 %`, millivolts RMS, degrees Celsius, and `g`-force—instead of feeding raw ADC counts or fixed sample counts.

**Q2: Why did you include WESAD "Amusement" inside the `non_stress` class instead of using only "Baseline"?**  
A: Amusement raises heart rate and facial/body activity *without* distress. Keeping amusement in `non_stress` prevents the classifier from simply mistaking mild excitement or movement for dangerous surgical stress.

**Q3: Why use Logistic Regression / lightweight trees instead of a deep neural network?**  
A: With ~15 subjects in WESAD, regularized tabular models on 12 physically meaningful cardiac + wrist features generalize far better across unseen people (`LeaveOneGroupOut`), train in seconds, run instantaneously on a Raspberry Pi 4, and explain *why* stress spiked (e.g., suppressed RMSSD HRV or elevated HR).

**Q4: How are WESAD signals used responsibly?**  
A: We cite Schmidt et al. (2018) for non-commercial STEM research, align Chest `ECG` + E4 `BVP/TEMP/ACC` directly with our AD8232 + wrist hardware, and drop `EDA`, `EMG`, and `Resp`.
