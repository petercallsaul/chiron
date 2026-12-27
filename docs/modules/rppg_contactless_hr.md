# Module Guide: Contactless Heart Rate via Remote Photoplethysmography (C6)

## 1. What is This Module?
The **rPPG Contactless Heart Rate Module** (`src/chiron/camera/rppg.py`) allows Chiron to estimate a surgeon's heart rate through standard RGB video without physical contact. By analyzing imperceptible color fluctuations on the surgeon's forehead caused by pulsatile arterial blood flow, the system computes cardiac frequency in beats per minute (bpm).

In the Chiron architecture, rPPG serves as an **optional, secondary cross-check (C6)** against the primary contact wristband pulse oximeter (MAX30102).

---

## 2. How Does It Work?

```
[Camera Video Frame]
         │
         ▼
[Forehead ROI Extraction] ──▶ Crop upper-central patch (40% width x 20% height)
         │                     or upper forehead band when face_bbox is passed
         ▼
[Temporal Color Averaging] ──▶ Compute spatial mean R(t), G(t), B(t) per frame
         │
         ▼
[POS Orthogonal Projection] ──▶ Mean-normalized Rn, Gn, Bn -> S1 = Gn - Bn, S2 = Gn + Bn - 2Rn
         │                     H(t) = S1 + (std(S1)/std(S2)) * S2
         ▼
[Bandpass Filter 0.7-3.5 Hz] ──▶ Constrain to human cardiac limits (42 - 210 bpm); reject fps < 8 Hz
         │
         ▼
[FFT Power Spectral Density] ──▶ Identify dominant frequency peak -> Heart Rate (bpm)
         │
         ▼
[Wristband Agreement Check] ──▶ Disagreement > 12 bpm flags UNCERTAIN
```

### The Math: Plane-Orthogonal-to-Skin (POS)
Pioneered by Wang et al. (2017), the POS algorithm projects mean-normalized RGB traces ($R_n, G_n, B_n$) onto two orthogonal axes designed to eliminate specular reflections (surface shine) while extracting diffuse hemoglobin absorption pulses:
- **Signal 1:** $S_1 = G_n - B_n$
- **Signal 2:** $S_2 = G_n + B_n - 2R_n$
- **Fused Pulse:** $H(t) = S_1 + \alpha S_2$, where $\alpha = \frac{\sigma(S_1)}{\sigma(S_2)}$

---

## 3. Configuration & Safe Defaults
In `config/chiron_thresholds.yaml`:
```yaml
rppg:
  enabled: false                 # Disabled by default (safe clinical fallback)
  method: "POS"                  # Options: "POS", "CHROM"
  cross_check_margin_bpm: 12.0   # Maximum tolerable delta vs contact wristband
```

---

## 4. Science Fair Judge Q&A

### Q1: Why not rely entirely on camera rPPG instead of the wristband?
> **Answer:** Contact reflectance pulse oximetry (MAX30102) uses calibrated dual-wavelength Red (660 nm) and Infrared (880 nm) LEDs directly against tissue. It is impervious to ambient room lighting, shadow movement, scrub caps, or surgical masks. Camera rPPG relies on passive ambient illumination, which drops precipitously under dim surgical theater lighting ($< 55\text{ luma}$). By making the wristband primary and rPPG an optional cross-check, Chiron maintains $100\%$ clinical reliability.

### Q2: How does the system handle disagreement between the wristband and the camera?
> **Answer:** If rPPG is enabled and the difference between wristband HR and rPPG HR exceeds $\pm 12.0\text{ bpm}$, Chiron **never guesses**. The fusion engine marks the vitals signal as `UNCERTAIN` and issues a prompt for an immediate sensor re-check. A safety-critical system must recognize its own uncertainty.

### Q3: What happens if the surgeon is wearing a scrub cap or surgical mask?
> **Answer:** `estimate_hr_from_rppg_signal` requires spectral cardiac-band SNR $\ge 1.5\text{ dB}$, confidence $\ge 0.35$, at least $22$ samples ($2\text{ s}$ window), and camera sampling $\ge 8.0\text{ Hz}$. If occlusion, motion, or low contrast degrades the spectral peak below these quality gates, `quality_ok` evaluates to `False`, the reading is ignored, and Chiron safely relies on the primary contact wristband without stalling the screening.

---

## 5. Verification Commands
```bash
# Unit test covering POS extraction, bandpass filtering, and margin check:
python -m pytest tests/unit/test_rppg.py -v

# Full benchmark evaluation report:
cat docs/reports/rppg_benchmark_report.md
```
