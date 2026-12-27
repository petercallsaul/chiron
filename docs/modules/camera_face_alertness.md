# Module Guide: Facial Alertness & Yawn/Pose Extraction — C1 to C3 (`chiron.camera.face_metrics`)

## What It Does
This module implements camera functions **C1, C2, and C3** using MediaPipe Face Mesh / FaceLandmarker landmarks:
- **C1 Eye Alertness (`compute_eye_aspect_ratio`, `EyeAlertnessTracker`):** Computes real-time Eye Aspect Ratio (**EAR**), blink rate (blinks/min), and **PERCLOS** (% of time eyes stay closed).
- **C2 Yawning (`compute_mouth_aspect_ratio`, `EyeAlertnessTracker`):** Computes Mouth Aspect Ratio (**MAR**) and counts only sustained yawns lasting at least `1.0 s` so normal speech is not miscounted.
- **C3 Head Droop / Pose (`compute_head_pose_and_chin_ratio`):** Computes 3D head yaw, pitch, and roll angles via Perspective-n-Point (`cv2.solvePnP`), plus the distance-invariant **chin-to-nose ratio**.

All extracted features combine into [`EyeAlertnessFeatures`](../../src/chiron/core/schemas.py) inside [`FaceAlertnessPipeline`](../../src/chiron/camera/face_metrics.py), strictly after the **C5 Quality Gate** passes. Face landmarks are used **exclusively for fatigue metrics**—never for emotion or identity recognition.

---

## Why It Exists
Surgical fatigue shows up reliably in slow eye closures (PERCLOS), repetitive yawning, and forward head nodding before a clinician self-reports exhaustion. Extracting compact geometry numbers on-device also preserves privacy by discarding raw video frames immediately.

---

## Key Formulas & Thresholds (`config/chiron_thresholds.yaml`)

1. **Eye Aspect Ratio — C1 (Soukupova & Cech):**
   Using 6 landmarks around each eye ($p_0, p_3$ horizontal corners; $(p_1, p_5)$ and $(p_2, p_4)$ vertical pairs):
   $$\text{EAR} = \frac{\|p_1 - p_5\| + \|p_2 - p_4\|}{2\,\|p_0 - p_3\|}$$
   - Closed threshold: $\text{EAR} < 0.21$ (`ear_closed_threshold`).
   - **PERCLOS:** $\frac{\text{closed frames}}{\text{valid frames}} \times 100\%$ (`caution >= 15%`, `unfit >= 30%`).
   - **Blink count:** Short closures ($0.04\text{--}0.75\text{ s}$) returning open contribute to blinks/min.

2. **Mouth Aspect Ratio & Yawn Count — C2:**
   Using 8 mouth perimeter points ($p_0, p_4$ corners; 3 vertical pairs):
   $$\text{MAR} = \frac{\|p_1 - p_7\| + \|p_2 - p_6\| + \|p_3 - p_5\|}{3\,\|p_0 - p_4\|}$$
   - Yawn threshold: $\text{MAR} \ge 0.65$ sustained continuously for $\ge 1.0\text{ s}$.

3. **Head Pose & Chin-to-Nose Ratio — C3:**
   - Normalized ratio:
     $$\text{chin\_nose\_ratio} = \frac{\|\text{chin}_{152} - \text{nose}_{1}\|}{\|\text{eye\_right}_{263} - \text{eye\_left}_{33}\|}$$
   - Dividing by outer inter-ocular distance makes the ratio independent of how far the surgeon stands from the camera. Head droop shrinks the ratio below `0.78` (`chin_nose_ratio_min`) and raises pitch beyond `18 deg`.

---

## How It Is Tested
- **Unit tests ([`test_face_metrics.py`](../../tests/unit/test_face_metrics.py)):** Verifies exact EAR/MAR arithmetic on synthetic eye/mouth polygons, verifies `chin_nose_ratio` drops below `0.78` under forward head droop, tests temporal blink + sustained yawn (`1.5 s` >= `1.0 s`) + PERCLOS counting in `EyeAlertnessTracker`, and validates `FaceAlertnessPipeline` with an injected landmark backend (zero webcam or binary downloads required in CI).

---

## Likely Judge Questions & Strong Answers

**Q: Why divide `chin-to-nose` distance by eye width?**  
A: Raw pixel distances change whenever someone leans closer or farther from the webcam. Taking a dimensionless ratio cancels out camera distance while still shrinking sharply when the head pitches downward.

**Q: Why require `yawn_min_duration_sec >= 1.0 s` before counting a yawn?**  
A: Speaking briefly opens the mouth and spikes MAR for 0.2–0.4 seconds. Requiring at least one full second of wide mouth opening filters out speech while catching true yawns.

**Q: Does Chiron run emotion recognition on the surgeon's face?**  
A: Never. Facial landmarks are strictly restricted to eye openness (EAR/PERCLOS), yawning (MAR), and head droop—never facial emotion classification.
