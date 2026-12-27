# WESAD Dataset Documentation & Labeling Rubric

## Citation & License Respect

When referencing or reporting results on WESAD in reports, posters, or presentations, cite the official paper and honor its non-commercial scientific terms:

> **Schmidt, P., Reiss, A., Duerichen, R., Marberger, C., & Van Laerhoven, K. (2018).** *Introducing WESAD, a Multimodal Dataset for Wearable Stress and Affect Detection.* Proceedings of the 20th ACM International Conference on Multimodal Interaction (ICMI '18), pp. 400–408.

- **License:** Non-commercial scientific / academic research use with explicit attribution to the authors.
- **Modality Alignment in Chiron:** Chiron aligns **WESAD RespiBAN Chest ECG (`700 Hz`) + Empatica E4 Wrist BVP (`64 Hz`), TEMP (`4 Hz`), ACC (`32 Hz`)** from `data['signal']['chest']['ECG']` and `data['signal']['wrist']` inside each `S*/S*.pkl` directly onto Chiron **AD8232 Single-Lead ECG (`125 Hz`, `DC 3.3V`)** + MAX30102/MAX30205/MPU6050 hardware. (`EDA`, `EMG`, `Resp` are excluded.)

---

## Dataset Overview

- **Subjects:** 15 participants (`S2`–`S17`, excluding `S1` & `S12` which had sensor faults in the public release)
- **Archive Size:** ~2.5–2.7 GB (`WESAD.zip` / extracted `S*/S*.pkl`)
- **Protocols per Subject:** Baseline (neutral reading, ~20 min), TSST acute mental stress (public speaking + mental arithmetic, ~10 min), Amusement (funny video clips, ~6.5 min), and Guided Meditation recovery phases.

---

## Official Labeling Rubric (Binary Stress vs Non-Stress)

Original WESAD 700 Hz ground-truth labels (`0` = not defined/transient, `1` = baseline, `2` = stress, `3` = amusement, `4` = meditation, `5/6/7` = ignore) are mapped strictly to binary classification for surgical screening:

| WESAD Raw Label | Protocol Condition | Chiron Binary Label | Included? | Rationale |
| :---: | :--- | :---: | :---: | :--- |
| `1` | Baseline | `0` (`non_stress`) | Yes | Calm resting physiology |
| `3` | Amusement | `0` (`non_stress`) | Yes | Arousal without distress (prevents trivial motion-only shortcut) |
| `2` | Stress (TSST) | `1` (`stress`) | Yes | Acute sympathetic stress + cognitive load |
| `0, 4, 5, 6, 7` | Transient / Meditation / Other | - | Dropped | Excluded unless >= 80% of the 30 s window belongs cleanly to `{1, 2, 3}` (`min_label_purity = 0.80`) |

---

## Device & Sampling-Rate Transfer (Empatica E4 -> Chiron Wrist Hardware)

Chiron transfers trained weights from Empatica E4 to custom Raspberry Pi 4 wrist sensors without requiring re-recording on subjects by engineering **physical, unit-calibrated, rate-invariant 30 s window features** (`src/chiron/ml/stress_pipeline.py`):

| Modality | WESAD Signal | Chiron Hardware Sensor | Sampling Rate Alignment Strategy |
| :--- | :--- | :--- | :--- |
| **PPG / BVP** | E4 Optical PPG (`64 Hz`) | `MAX30102` IR/Red (`100 Hz`) | FFT peak heart rate (`0.6–3.5 Hz` -> BPM), mean-normalized AC RMS ratio, peak-interval HRV SDNN (`ms`) |
| **Single-Lead ECG** | RespiBAN Chest ECG (`700 Hz`, `mV`) | `AD8232 + ADS1115` (`125 Hz`, `3.3V` -> `mV`) | QRS R-peak detection across `fs_hz`, ECG HR (`bpm`), RMS amplitude (`mV`), beat-to-beat RMSSD HRV (`ms`), `pNN50 (%)` |
| **Skin Temp** | E4 Thermopile (`4 Hz`, `°C`) | `MAX30205` (`5 Hz`, calibrated `°C`) | Mean & std (`°C`), time-axis slope (`°C/s`) |
| **3-Axis ACC** | E4 (`32 Hz`, `1/64 g` raw counts) | `MPU6050` (`100 Hz`, `g`) | Convert E4 counts `/ 64.0 -> g`, then compute gravity magnitude mean & std (`g`) |

Validation uses **Leave-One-Subject-Out (LOSO)** (`LeaveOneGroupOut` across all 15 subjects) so every test window comes from a completely unseen individual.

---

## How to Run on Real WESAD Data

1. Download WESAD (~2.5 GB, confirm non-commercial academic use) and place extracted `S2/S2.pkl ... S17/S17.pkl` under `datasets/raw/WESAD/`.
2. Run feature extraction and LOSO training locally:

```powershell
d:\Cap\.venv\Scripts\python.exe scripts/train_stress.py --wesad-root datasets/raw/WESAD
```

Outputs:
- `datasets/processed/wesad_features.csv` (cached extracted wrist features, a few MB)
- `models/stress_model.joblib`
- `docs/reports/stress_model_report.md`

## Resuming Partial Download & Candidate Model Tuning (1B)

- If `datasets/raw/WESAD.zip` was partially downloaded, resume later in place with `curl.exe -L -C - -o datasets/raw/WESAD.zip <url>` (in Windows PowerShell, `curl.exe` avoids the `Invoke-WebRequest` alias) before extracting into `datasets/raw/WESAD/`.
- `scripts/train_stress.py` evaluates `LogisticRegression` first via Leave-One-Subject-Out (LOSO) CV and automatically benchmarks `RandomForestClassifier` and `HistGradientBoostingClassifier` when baseline misses `Accuracy >= 80%` or `FNR <= 10%` (`--target-accuracy`, `--target-fnr`, `--no-tune`).
