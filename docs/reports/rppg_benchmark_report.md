# Contactless rPPG (C6) Benchmark & Evaluation Report

- **Generated (UTC):** `2026-11-30T19:41:59+00:00`
- **Public Video Datasets (UBFC-rPPG / PURE) Status:** `pending_real_data`
- **Active Local Benchmark:** `synthetic_optical_benchmark` (deterministic RGB pulse simulation at 60 / 75 / 110 bpm, 20 FPS, 6 s windows)

## 1. Executive Summary
Remote photoplethysmography (rPPG) in `src/chiron/camera/rppg.py` acts strictly as an **optional, non-blocking secondary cross-check (C6)** on primary contact pulse oximetry (`MAX30102`). Both Plane-Orthogonal-to-Skin (POS) and Chrominance (CHROM) extractors are verified on controlled synthetic optical sequences and rejected safely on sub-Nyquist frame rates (`fps < 8.0`).

## 2. Literature & Benchmark Datasets
- **POS Reference:** Wang, W., den Brinker, A. C., Stuijk, S., & de Haan, G. (2017). *Algorithmic Principles of Remote PPG.* IEEE Transactions on Biomedical Engineering (TBME).
- **CHROM Reference:** de Haan, G., & Jeanne, V. (2013). *Robust Pulse Rate from Chrominance-Based rPPG.* IEEE TBME.
- **Standard Human Video Datasets:** **UBFC-rPPG** and **PURE** -> **`pending_real_data`** (raw subject videos not executed locally).

### Measured In-Memory `synthetic_optical_benchmark` (60 / 75 / 110 bpm @ 20 FPS)
| Method | Synthetic MAE | Mean Band SNR | Host CPU Latency | Benchmark Scope |
| :--- | :--- | :--- | :--- | :--- |
| **POS** | `0.533 bpm` | `+8.13 dB` | `9.76 ms` | `synthetic_optical_benchmark` |
| **CHROM** | `0.533 bpm` | `+8.09 dB` | `4.21 ms` | `synthetic_optical_benchmark` |

*Note: Synthetic benchmarks prove mathematical bandpass, POS/CHROM projection, and peak estimation correctness; they do not substitute for UBFC-rPPG / PURE evaluation on human subjects.*

## 3. Mathematical Formulation (POS)
Given temporal RGB channel traces $[R(t), G(t), B(t)]^T$ normalized by their temporal means $[R_n(t), G_n(t), B_n(t)]^T$:
$$S_1(t) = G_n(t) - B_n(t), \qquad S_2(t) = G_n(t) + B_n(t) - 2R_n(t)$$
$$H(t) = S_1(t) + \frac{\sigma(S_1)}{\sigma(S_2)} S_2(t)$$
FFT PSD peak search is restricted to `[0.70 Hz, 3.50 Hz]` (`42 - 210 bpm`), with sub-8.0 Hz frame sequences flagged `quality_ok = False`.

## 4. Operational Limitations & Why `rppg.enabled` Is False by Default
1. **Low Illumination:** Ambient lighting below `55.0` luma degrades camera SNR; C5 blocks acquisition before rPPG runs.
2. **Surgical Headwear Occlusion:** Scrub caps, loupes, and surgical masks obstruct cheek and forehead ROIs.
3. **Motion & Pose Sensitivity:** Motion exceeding `12.0 px` or head tilt > `18.0°` introduces motion harmonics.
4. **Skin Phototype Contrast Variance:** Melanin absorption modulates diffuse green channel signal amplitude across skin tones.
5. **Sub-Nyquist Rejection:** Camera streams `< 8.0 Hz` cannot resolve the `3.50 Hz` (`210 bpm`) cardiac upper bound and automatically fail `quality_ok`.

In `config/chiron_thresholds.yaml`, live defaults are `enabled: false`, `method: "POS"`, `cross_check_margin_bpm: 12.0`. Contact `MAX30102` remains authoritative; if rPPG is enabled and disagrees by `> 12.0 bpm`, vitals degrade to `UNCERTAIN`.

## 5. Verification Commands
```bash
python -m pytest tests/unit/test_rppg.py tests/integration/test_scenario_suite.py -v
```
