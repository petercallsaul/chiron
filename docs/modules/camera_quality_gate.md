# Module Guide: Camera Quality Gate — C5 (`chiron.camera.quality_gate`)

## What It Does
Before any camera screening metric is trusted, [`evaluate_quality_gate`](../../src/chiron/camera/quality_gate.py) runs **Function C5** on the incoming [`CameraFrame`](../../src/chiron/camera/interfaces.py) and face detection result. It returns a [`QualityGateStatus`](../../src/chiron/core/schemas.py) saying whether framing and lighting are clean—or exact human-readable retry instructions (e.g., *"Increase lighting: scene is too dark"*, *"Hold head upright and look straight at the camera"*).

---

## Why It Exists
Computer vision features like eye closure (`EAR`) and head pitch become noisy or completely wrong if the operating room anteroom is too dark, the surgeon is turned sideways, or the surgeon moves rapidly. Refusing bad frames upfront prevents false **"UNFIT"** or false **"FIT"** alarms.

---

## Key Thresholds (`config/chiron_thresholds.yaml`)

| Check | Parameter | Threshold | Action on Failure |
| :--- | :--- | :--- | :--- |
| **Face detected** | `face_detected`, `min_face_confidence` | `True`, $\ge 0.70$ | Ask surgeon to center face |
| **Dark scene** | `min_luma` | $\ge 55.0$ | Ask to increase lighting |
| **Glare / overexposure** | `max_luma` | $\le 240.0$ | Ask to reduce direct glare |
| **Head orientation** | `max_yaw_deg`, `max_pitch_deg`, `max_roll_deg` | $\le 18^\circ, 18^\circ, 15^\circ$ | Ask to look straight ahead |
| **Stillness** | `max_motion_px` | $\le 12.0\text{ px}$ | Ask to hold still |

Frame-to-frame motion is estimated via Euclidean displacement of the tracked nose center $(x_t, y_t)$ relative to $(x_{t-1}, y_{t-1})$ (`estimate_frame_motion_px`).

---

## How It Is Tested
- **Unit tests ([`test_quality_gate.py`](../../tests/unit/test_quality_gate.py)):** Tests every `CameraDefect` (`NONE`, `DARK`, `NO_FACE`, `TILTED`, `HIGH_MOTION`) plus low detection confidence and overexposed glare frames (`luma = 252`), verifying exact guidance prompts and pass/fail flags.

---

## Likely Judge Questions & Strong Answers

**Q: Why block bad frames instead of clamping outlier values downstream?**  
A: An uncentered face or harsh shadow makes eye landmarks jitter violently, creating fake blinks. Gating bad inputs and guiding the user ensures every logged feature comes from a valid measurement.

**Q: Can lighting thresholds be adapted to a different hospital lighting setup?**  
A: Yes. Every threshold (`min_luma`, `max_luma`, pose angles, motion limit) lives in one file ([`chiron_thresholds.yaml`](../../config/chiron_thresholds.yaml)) with no magic constants buried in code.
