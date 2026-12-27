# Module Guide: Sensor Calibration & Privacy-Safe Logging (`calibration` & `logging_utils`)

## What It Does
1. **Per-sensor calibration ([`chiron.sensors.calibration`](../../src/chiron/sensors/calibration.py) & [`calibrate_sensors.py`](../../scripts/calibrate_sensors.py)):** Compares repeated raw readings from Chiron's wrist sensors against a known reference device (such as a hospital pulse oximeter or digital thermometer), computes per-channel additive offsets and IMU stationary drift bias, saves them to `config/calibration_offsets.json`, and generates a human-readable report at `docs/reports/sensor_calibration_report.md`.
2. **Privacy-safe event logging ([`chiron.core.logging_utils`](../../src/chiron/core/logging_utils.py)):** Appends structured JSON-Lines (`.jsonl`) records of sensor readings, calibration runs, and session state changes while actively stripping any keys containing raw video or image buffers (`frame_rgb`, `raw_frame`, `video_bytes`, `bgr_frame`).

---

## Why It Exists
- **Capstone sensor calibration requirement:** Low-cost wrist modules can have small systematic bias (for example, skin temperature reading $0.3\text{ }^\circ\text{C}$ lower than a reference probe, or a gyroscope drifting $0.5\text{ }^\circ/\text{s}$ when lying still on a table). Measuring against a reference device lets us prove reduced **Mean Absolute Error (MAE)** after calibration.
- **Privacy by architecture:** Chiron screens surgeons without recording identifiable video. Even if a debug dictionary accidentally includes a camera frame buffer, `AssessmentLogger` deletes those fields before writing to disk.

---

## Key Formulas & Thresholds

1. **Scalar Channel Offset (`calibrate_scalar_offsets`):**
   For $N$ paired samples $(m_i, r_i)$ where $m_i$ is raw sensor output and $r_i$ is reference truth:
   $$\text{offset} = \frac{1}{N}\sum_{i=1}^{N}(r_i - m_i), \qquad \text{calibrated}_i = m_i + \text{offset}$$
   $$\text{MAE}_{\text{before}} = \frac{1}{N}\sum_{i=1}^{N}|m_i - r_i|, \qquad \text{MAE}_{\text{after}} = \frac{1}{N}\sum_{i=1}^{N}|(m_i + \text{offset}) - r_i|$$
   Zero-mean sensor bias collapses to $\text{MAE}_{\text{after}} \approx 0$ (leaving only small random sensor noise).

2. **Stationary IMU Bias Vector (`calibrate_gyro_accel_bias`):**
   With the wristband resting flat on a level bench:
   - True angular velocity is $[0, 0, 0]\text{ }^\circ/\text{s}$, so $\text{bias}_{\text{gyro}} = \bar{\omega}$.
   - True gravity vector is $[0, 0, +1.0]\text{ }g$, so $\text{bias}_{\text{accel}} = \bar{a} - [0, 0, 1.0]$.
   During live reads, drivers subtract both vectors (`raw - bias`).

---

## How It Is Tested
- **Calibration unit tests (`tests/unit/test_calibration.py`):** Verifies signed scalar offset (`[74, 76, 75]` vs `72` produces `-3.0` offset and lowers MAE), stationary gyro/accel drift removal, and end-to-end JSON + Markdown generation via `run_calibration_session`.
- **Logging unit tests (`tests/unit/test_logging.py`):** Verifies `configure_logging` + `AssessmentLogger` emit valid JSONL events with forbidden camera frame keys excluded.

---

## Likely Judge Questions & Strong Answers

**Q: How do you prove sensor calibration actually improved accuracy?**  
A: `scripts/calibrate_sensors.py` records both `mae_before` and `mae_after` in `docs/reports/sensor_calibration_report.md` against the named reference instrument, showing the exact numeric reduction in average error per channel.

**Q: Why subtract `[0, 0, +1.0]g` during accelerometer calibration instead of `[0, 0, 0]`?**  
A: When an IMU sits flat on a table on Earth, gravity pulls down with $1\text{ }g$ along the Z-axis. Subtracting $[0, 0, +1.0]\text{ }g$ removes only sensor error while preserving gravity's true $1\text{ }g$ reading.

**Q: What stops the logger from leaking surgeon camera frames?**  
A: `AssessmentLogger._write_record` passes every event recursively through `_sanitize_value`, deleting keys like `frame_rgb` and `raw_frame` before JSON serialization. Video exists only transiently in RAM.
