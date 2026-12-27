# Chiron Milestone 4 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` with `antigravity-orchestrator-worker` module batching, `/fullstack` skill gating, and strict TDD (`superpowers:test-driven-development`).

**Goal:** Implement real offline dataset feature extractors, subject-independent CV training pipelines (`UTA-RLDD` fatigue with 3-class + `<80%` binary fallback; `WESAD` wrist-only binary stress with Empatica E4 -> Chiron domain normalization), Google Colab extractor notebook & CLI script for UTA-RLDD (**Option C** + **Option E**), Pi runtime `.joblib` inference wrappers, honest evaluation reports, dataset READMEs/rubrics, and plain-English module docs without initiating any `>1 GB` download.

**Fullstack Skill Matrix (M4):**
- **Active in M4:** `fullstack`, `antigravity-orchestrator-worker`, `superpowers:writing-plans`, `superpowers:test-driven-development`, `superpowers:verification-before-completion`.
- **Deferred to M5 / Sign-in:** `mobbin` (awaiting user sign-in), `figma`, `firebase`, `vercel:react-best-practices`, `chrome-devtools-plugin`.
- **Excluded (Domain Mismatch):** `android-cli`, `science/*`, `canva`, `google-maps-platform`, `bigquery-*`, `harness-antigravity`.

---

### Task M4.1: Shared ML Evaluation & Dataset Contracts (`chiron.ml.evaluation`)

- **Files:** `src/chiron/ml/evaluation.py`, `tests/unit/test_ml_evaluation.py`.
- Compute exact confusion matrix, accuracy, precision, recall, F1, false-negative rate (`FNR = FN / (FN + TP)`), and render honest Markdown evidence reports (`real_dataset` vs `pending_real_data`).

### Task M4.2: UTA-RLDD Fatigue Feature Extraction, Training & Inference (`chiron.ml.fatigue_*`)

- **Files:** `src/chiron/ml/fatigue_pipeline.py`, `src/chiron/ml/fatigue_inference.py`, `scripts/extract_uta_rldd_colab.py`, `scripts/train_fatigue.py`, `notebooks/uta_rldd_colab_extractor.ipynb`, `tests/unit/test_fatigue_ml.py`, `docs/datasets/UTA_RLDD_README.md`, `docs/modules/fatigue_ml.md`.
- Parse official UTA-RLDD filenames (`0` alert, `5` low vigilance, `10` drowsy), run subject-grouped 5-fold CV on C1–C3 features (`ear`, `blink_rate_bpm`, `perclos_pct`, `mar`, `yawn_count`, `head_pitch_deg`, `chin_nose_ratio`), automatically switch to binary (`alert` vs `not_alert`) fallback if 3-class accuracy `< 0.80`, and provide Pi `FatigueClassifier`.

### Task M4.3: WESAD Stress Feature Transfer, LOSO Training & Inference (`chiron.ml.stress_*`)

- **Files:** `src/chiron/ml/stress_pipeline.py`, `src/chiron/ml/stress_inference.py`, `scripts/train_stress.py`, `tests/unit/test_stress_ml.py`, `docs/datasets/WESAD_README.md`, `docs/modules/stress_ml.md`.
- Parse official WESAD `SX/SX.pkl` (`wrist` BVP 64 Hz, EDA 4 Hz, TEMP 4 Hz, ACC 32 Hz + 700 Hz labels `{1,3}->0`, `{2}->1`), extract rate-invariant 30 s features matching Chiron wrist sensors (`MAX30102`, `ADS1115 GSR`, `MAX30205`, `MPU6050`), run subject-wise LOSO/GroupKFold CV, export `.joblib`, and provide Pi `StressClassifier`.
