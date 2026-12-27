# Module Guide: Camera Hands Tremor Cross-Check — C4 (`chiron.camera.hands_tremor`)

## What It Does
This module implements camera function **C4** during the 20-second hands-out test:
- Uses MediaPipe Hands (21 landmarks per hand) via [`MediaPipeHandsBackend`](../../src/chiron/camera/hands_tremor.py) to track the wrist (`0`) and all five fingertips (`4, 8, 12, 16, 20`).
- Computes a **palm-scale normalized trajectory** (`extract_normalized_hand_point`) and applies the shared `4–12 Hz` FFT integrator in [`HandsTremorTracker`](../../src/chiron/camera/hands_tremor.py) (30 fps camera Nyquist $= 15\text{ Hz} > 12\text{ Hz}$).
- Runs [`HandsTremorPipeline`](../../src/chiron/camera/hands_tremor.py) to cross-check camera band energy against gyroscope band power inside [`evaluate_tremor_cross_check`](../../src/chiron/ml/tremor_fft.py).

---

## Why It Exists
Relying on only one sensor for surgical hand steadiness has blind spots: a wrist strap might slip or capture a bump, while a webcam alone can lose sight of the hand if occlusion occurs. Comparing two independent physical modalities (**rotational wrist IMU** vs **optical fingertip displacement**) catches sensor faults immediately.

---

## Key Formulas & Thresholds

1. **Distance-Invariant Palm Normalization:**
   Let wrist landmark be $p_0$ and middle-finger MCP joint be $p_9$:
   $$s_{\text{palm}} = \|p_9 - p_0\|_2, \qquad \mathbf{c}(t) = \frac{1}{6\,s_{\text{palm}}} \sum_{k \in \{0,4,8,12,16,20\}} \mathbf{p}_k(t)$$
   Dividing pixel motion by palm length guarantees that shaking $5\text{ px}$ at arm's length vs $10\text{ px}$ twice as close to the lens yields the exact same dimensionless tremor score.

2. **Minimum Frame Validity Guard:**
   At least 8 frames and $\ge 50\%$ valid hand detections (`valid_ratio >= 0.50`) are required; otherwise `camera_valid = False` marks tremor **`UNCERTAIN`** and triggers a re-test.

---

## How It Is Tested
- **Unit tests ([`test_hands_tremor.py`](../../tests/unit/test_hands_tremor.py)):** Proves exact distance invariance when doubling palm scale ($200\text{ px}$ vs $100\text{ px}$), verifies steady vs $6.5\text{ Hz}$ shaking hand sequences, checks `< 50%` missing-hand failure protection, and verifies end-to-end cross-check agreement (`OK`) vs disagreement (`UNCERTAIN`, `retest_required=True`).

---

## Likely Judge Questions & Strong Answers

**Q: Can a 30 fps webcam legally measure a 12 Hz tremor without aliasing?**  
A: Yes. By the Nyquist sampling theorem, $f_{\text{Nyquist}} = 30 / 2 = 15\text{ Hz}$, which strictly covers the full $4\text{--}12\text{ Hz}$ physiological tremor band (and our FFT automatically clamps cleanly below $0.48\,f_s$ if frame rates drop).

**Q: Why divide landmark coordinates by palm length?**  
A: Pixel movement grows as a surgeon holds their hands closer to the camera. Dividing by palm span cancels out camera distance so thresholds in `chiron_thresholds.yaml` remain physically consistent for any setup.
