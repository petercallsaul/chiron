# Module Guide: Gyroscope Tremor FFT & Cross-Check (`chiron.ml.tremor_fft`)

## What It Does
This module transforms the 20-second wrist IMU recording (`MPU6050`, 100 Hz) into an objective frequency-domain tremor score and cross-checks it against camera hand tracking:

- `compute_fft_band_power`: Converts time-series data into a Hann-windowed Fast Fourier Transform (**FFT**) power spectrum using Parseval's theorem, integrates power strictly inside the configured tremor band ($4\text{--}12\text{ Hz}$), and identifies the dominant peak frequency.
- `compute_gyro_tremor_power`: Normalizes total 3-axis gyroscope 4–12 Hz band power onto $[0, 1]$ (`0.08` caution, `0.20` unfit in `config/chiron_thresholds.yaml`).
- `evaluate_tremor_cross_check`: Compares gyroscope band power against camera hand tremor energy; if either sensor fails or they disagree beyond `cross_check_margin` ($0.12$), it flags **`UNCERTAIN`** and sets `retest_required = True`.

---

## Why It Exists
- **Isolating real tremor from gentle motion:** Slowly moving a hand while adjusting posture creates power around $0.5\text{--}2\text{ Hz}$, whereas pathological/fatigue micro-tremor concentrates between **$4\text{ and }12\text{ Hz}$**. Using an FFT band filter ignores slow drift completely.
- **Scale normalization avoids noise false alarms:** Simply computing `band_power / total_power` would look high even when a hand is dead still (flat white noise spreads $8/50 = 16\%$ of its tiny energy in $4\text{--}12\text{ Hz}$). Dividing by a calibrated severe-tremor full-scale reference ($25\text{ (deg/s)}^2 \leftrightarrow 5\text{ deg/s}$ RMS) keeps stationary sensor noise near $0.001$ while catching real tremor cleanly.

---

## Key Formulas & Thresholds (`config/chiron_thresholds.yaml`)

1. **DC-Removed Windowed FFT:**
   $$\tilde{x}_i[n] = \bigl(x_i[n] - \bar{x}_i\bigr) \cdot \frac{w_{\text{Hann}}[n]}{\sqrt{\text{mean}(w_{\text{Hann}}^2)}}$$
2. **4–12 Hz Band Power & Normalization:**
   $$P_{4\text{--}12} = \sum_{4 \le f_k \le \min(12, 0.48 f_s)} \sum_{i \in \{x,y,z\}} \text{PSD}_i[k], \qquad E_{\text{gyro}} = \text{clip}\!\left(\frac{P_{4\text{--}12}}{25.0},\; 0,\; 1\right)$$
3. **Cross-Check Agreement Rule:**
   $$\Delta = \bigl|E_{\text{gyro}} - E_{\text{camera}}\bigr| > 0.12 \implies \text{status} = \text{UNCERTAIN},\quad \text{retest\_required} = \text{True}$$

---

## How It Is Tested
- **Unit tests ([`test_tremor_fft.py`](../../tests/unit/test_tremor_fft.py)):** Injects $1\text{ Hz}$ drift (`< 0.02`), $6.0\text{ Hz}$ mild tremor (`[0.08, 0.20)`), $7.5\text{ Hz}$ strong tremor (`>= 0.20`), Nyquist-constrained 20 Hz signals, mock `FIT` vs `UNFIT_TREMOR` profiles, and forced gyro-vs-camera divergence triggering `UNCERTAIN` + `retest_required=True`.

---

## Likely Judge Questions & Strong Answers

**Q: Why target 4–12 Hz instead of 0–50 Hz total movement?**  
A: Voluntary postural sway occurs below 2 Hz, while essential, physiologic, and acute fatigue-induced hand tremors fall in 4–12 Hz. Filtering in frequency space rejects slow arm adjustments.

**Q: What happens if a surgeon accidentally bumps the wristband during the test?**  
A: A single bump spikes the IMU reading without matching camera hand oscillation ($\Delta > 0.12$). Instead of unfairly labeling the surgeon Unfit, Chiron marks tremor **UNCERTAIN** and requests a clean 20-second re-test.
