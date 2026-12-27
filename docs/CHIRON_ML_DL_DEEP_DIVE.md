# Chiron (Pre-Op Surgical Readiness System): Complete ML & DL Technical Deep-Dive

- **System Version / Artifacts:** `fatigue_model.joblib` (`2.45 MB`), `stress_model.joblib` (`552 KB`), YuNet CNN (`232.6 KB`), MediaPipe FaceLandmarker (`3.76 MB`), BlazePalm ONNX (`3.91 MB`), HandPose ONNX (`4.10 MB`), HandLandmarker Task (`7.82 MB`), Haar Cascade XML (`930.1 KB`)
- **Edge Compute Target:** Raspberry Pi 4B (`aarch64` / ARMv8 Cortex-A72) + FastAPI/Uvicorn Local Sidecar (`port 8420`)
- **Operator Workstation:** Electron + React + Vite Desktop Client (`Chiron Pre-Op Screening.exe`) + Cloud Sync (Firebase Firestore)
- **Total Screening Budget:** `<= 90.0 s` continuous acquisition (`BASELINE 30 s` -> `TREMOR 20 s` -> `ALERTNESS 30 s`)

---

## 1. End-to-End ML/DL System Formulation

From a Machine Learning and Deep Learning systems perspective, **Chiron** is a **multi-stage, heterogeneous, privacy-preserving multimodal inference pipeline**. Rather than training a monolithic end-to-end 3D-CNN or Vision-Language Transformer directly on raw surgical video and multi-rate biomedical waveforms (which would severely overfit on 15-to-40 subject cohorts and violate biometric privacy), Chiron decomposes pre-operative readiness into a **four-tier hierarchical architecture**:

1. **Tier 1 — Real-Time Neural Perception (Pre-Trained Edge CNNs / Landmarkers):** Extracts canonical geometric coordinate manifolds ($468\text{-point}$ 3D face mesh or 5-point anchor boxes; $21 \times 3$ articulated hand pose landmarks; ROI skin patches) at $12\text{–}30\text{ Hz}$ on CPU (`aarch64` or `x86_64`). Zero raw video tensors are persisted to disk.
2. **Tier 2 — Physics-Informed & Spectral Feature Engineering:** Maps variable-rate raw sensor waveforms (AD8232/ADS1115 ECG at $125\text{ Hz}$, MAX30102 Red/IR PPG at $100\text{ Hz}$, MLX90614/MAX30205 Skin Temp at $5\text{ Hz}$, MPU6050 IMU at $100\text{ Hz}$) and camera landmark trajectories into **sampling-rate-invariant scalar feature vectors** ($x_{\text{fatigue}} \in \mathbb{R}^7$, $x_{\text{stress}} \in \mathbb{R}^{12}$, plus spectral tremor and cardiac biomarkers).
3. **Tier 3 — Subject-Independent Tabular ML Classifiers:** Two calibrated supervised ensembles (`fatigue_model.joblib` trained on UTA-RLDD; `stress_model.joblib` trained on WESAD) map the invariant feature tensors into calibrated risk probabilities $P(\text{drowsy} \mid x_{\text{fatigue}})$ and $P(\text{stress} \mid x_{\text{stress}})$.
4. **Tier 4 — Risk-Calibrated Multimodal Late Fusion & Clinical Guardrails:** Combines ML posteriors with deterministic physiological bounds (ECG/PPG vitals, Parseval PSD hand tremor, optional POS/CHROM rPPG cross-check, and physiological alert guardrails) into a final readiness decision $y \in \{\text{READY}, \text{CAUTION}, \text{UNFIT}\}$, plus deterministic roster escalation (`select_replacement_surgeon`).

### 1.1 High-Level Inference & Dataflow Graph

```text
+--------------------------------------------------------------------------------------------------+
| TIER 0: PHYSICAL TRANSDUCERS & OPTICAL ACQUISITION                                               |
|  Camera (640x480 @ 30 Hz) | AD8232/ADS1115 ECG (125 Hz) | MAX30102 PPG (100 Hz) | IMU (100 Hz)   |
+-------------+-----------------------------+--------------------------+---------------+-----------+
              |                             |                          |               |
              v                             |                          |               |
+---------------------------------+         |                          |               |
| TIER 1: NEURAL PERCEPTION (CV)  |         |                          |               |
| - C5 Quality Gate (Luma/Blur)   |         |                          |               |
| - FaceMesh 468-pt / YuNet ONNX  |         |                          |               |
| - BlazePalm + HandPose 21-pt    |         |                          |               |
+------+------------------+-------+         |                          |               |
       |                  |                 v                          v               v
       |                  |       +---------------------------------------------------------------+
       |                  |       | TIER 2: DIGITAL SIGNAL PROCESSING & GEOMETRIC INVARIANTS      |
       |                  +------>| - C1 EAR / PERCLOS / Blinks, C2 MAR / Yawns, C3 SQPNP 3D Pose |
       |                          | - C4 Palm-Normalized 4-12 Hz FFT + MPU6050 Gyro 4-12 Hz PSD   |
       v                          | - ECG R-Peak RMSSD/pNN50/HR + PPG Parabolic FFT & SpO2 Ratio  |
+------------------------+        | - C6 Optional POS / CHROM rPPG Subspace Projection            |
| Discarded Raw Frames   |        +------------------+--------------------------+-----------------+
| (Zero Biometric Disk   |                           |                          |
|  Retention Policy)     |                           v                          v
+------------------------+        +--------------------------+  +---------------------------------+
                                  | TIER 3A: FATIGUE ML      |  | TIER 3B: STRESS ML              |
                                  | x_f in R^7 -> StdScaler  |  | x_s in R^12 -> RandomForest     |
                                  | -> Soft-Vote (RF+ET+HGB) |  | (160 trees, depth 8, balanced)  |
                                  | -> P(drowsy | x_f)       |  | -> P(stress | x_s)              |
                                  +------------+-------------+  +---------------+-----------------+
                                               |                                |
                                               +---------------+----------------+
                                                               |
                                                               v
                                  +---------------------------------------------------------------+
                                  | TIER 4: LATE FUSION, HARD OVERRIDES & RESPONSE POLICY         |
                                  | Score = 0.30*Fatigue + 0.20*Stress + 0.25*Vitals + 0.25*Tremor|
                                  | + Physiological Guardrails + Roster Escalation + Sync Queue   |
                                  +---------------------------------------------------------------+
```

---

## 2. Tier 1: Deep Learning Computer Vision Models

Chiron embeds pre-trained neural vision models stored under `models/` and exposed with hardware-adaptive backend fallback logic (`MediaPipe` Tasks/Solutions -> `OpenCV DNN ONNX` -> classical `Haar Cascade`) so inference continues smoothly across both `x86_64` workstations and Raspberry Pi 4 ARM CPUs (`is_mediapipe_cpu_compatible()` probes a subprocess to avoid `SIGILL` crashes from incompatible TFLite C++ delegates on ARMv8).

### 2.1 Face Detection & 3D Facial Landmarking Pipeline

| Component | Model File | Size | Architecture / Mechanism | Input & Output Contract | Runtime Role |
| :--- | :--- | ---: | :--- | :--- | :--- |
| **Primary Landmark Graph** | `face_landmarker.task` | `3.76 MB` | MediaPipe TFLite FaceLandmarker (BlazeFace SSD detector + attention-mesh regressor) | RGB image -> `468` (or `478` with iris) normalized 3D landmarks $(x, y, z) \in [0, 1]^3$ + $4 \times 4$ transformation matrix | Primary face geometry & pose (`src/chiron/camera/face_metrics.py`) |
| **ONNX CNN Fallback** | `face_detection_yunet_2023mar.onnx` | `232.6 KB` | **YuNet** (compact anchor-free MobileNet-style depthwise separable CNN via `cv2.FaceDetectorYN`) | BGR image $(W \times H \times 3)$, `score_threshold` clamped to $[0.30, 0.60]$, `nms_threshold = 0.30`, `top_k = 5` -> 15-float vector (bbox, 5 keypoints, score) | Ultra-fast ARM/Pi 4 CPU inference when MediaPipe C++ fails |
| **Classical CV Baseline** | `haarcascade_frontalface_default.xml` | `930.1 KB` | Viola-Jones AdaBoost Cascade of Haar-like integral image features (`cv2.CascadeClassifier`) | Grayscale image, `scaleFactor = 1.1`, `minNeighbors = 3`, `minSize = 8%` frame dims -> $(x, y, w, h)$ | Last-resort zero-dependency detector if ONNX fails |

#### How YuNet & Haar Map Into the Shared $468$-Point Geometric Interface

To keep all downstream feature extractors (`EyeAlertnessTracker`, `compute_head_pose_and_chin_ratio`, `FaceAlertnessPipeline`) completely decoupled from the detector implementation, `OpenCVFaceBackend` synthesizes a compatible $(468, 3)$ landmark tensor from YuNet's 5 native facial keypoints (`right_eye`, `left_eye`, `nose`, `mouth_right`, `mouth_left`):

- **Synthetic Eye Topology:** Given $\Delta_{\text{eye}} = \| \text{le} - \text{re} \|_2$, each eye center is expanded horizontally by $w_{\text{eye}} = 0.25 \cdot \Delta_{\text{eye}}$ and vertically by $h_{\text{eye}} = 0.08 \cdot \Delta_{\text{eye}}$ across indices `(33, 133, 160, 158, 144, 153)` (left) and `(362, 263, 385, 387, 380, 373)` (right).
- **Orientation Estimation in YuNet:** Planar roll $\phi = \text{atan2}(\Delta y_{\text{eye}}, \Delta x_{\text{eye}})$, normalized horizontal nose offset yaw $\psi \in [-90^\circ, 90^\circ]$, and vertical nose-eye offset pitch $\theta \in [-90^\circ, 90^\circ]$.

### 2.2 Two-Stage Hand Detection & 21-Keypoint Pose Graph (C4 Tremor)

To isolate hand micro-tremor without background background drift, Chiron runs a **two-stage cascaded neural pipeline** implemented both via MediaPipe Tasks (`hand_landmarker.task`, `7.82 MB`) and direct OpenCV DNN ONNX execution (`MPPalmDet` + `MPHandPose`):

1. **Stage 1 — BlazePalm Detector (`palm_detection_mediapipe_2023feb.onnx`, `3.91 MB`):**
   - **Preprocessing:** Aspect-ratio-preserving letterbox resize and zero-padding to input tensor shape $(1, 192, 192, 3)$, BGR-to-RGB conversion, normalized float32 in $[0.0, 1.0]$.
   - **Forward Head:** Regresses dense anchor deltas `(box_delta, landmark_delta)` across multi-scale SSD anchor boxes plus raw logits `score`.
   - **Postprocessing:** Applies sigmoid activation $\sigma(z) = \frac{1}{1 + e^{-z}}$, decodes $4$ bounding-box coordinates plus $7$ rigid palm/knuckle keypoints relative to anchor centers, filters via `cv.dnn.NMSBoxes(..., nms_threshold=0.3)` and `score_threshold = max(0.55, min_conf)`.

2. **Stage 2 — HandPose Landmark Regressor (`handpose_estimation_mediapipe_2023feb.onnx`, `4.10 MB`):**
   - **Affine Hand Alignment:** Rather than regressing pose on an unaligned bounding box, `MPHandPose._preprocess` shifts (`PALM_BOX_SHIFT_VECTOR = [0, -0.4]`), enlarges (`3x` / `4x`), computes the canonical palm up-vector between landmark `0` (palm base) and landmark `2` (middle-finger MCP), and applies `cv.warpAffine` to rotate the hand crop upright into a normalized $(1, 224, 224, 3)$ RGB tensor scaled by `1/255.0`.
   - **Multi-Task Outputs:** Returns four output heads: `landmarks` (`21 x 3` screen-space coordinates with depth $z$ relative to wrist), `conf` (presence probability thresholded by `conf_threshold`), `handedness` ($[0, 1]$ Left/Right classification), and `landmarks_word` (`21 x 3` metric world-space coordinates). Inverse affine transformation maps landmarks back to original image pixels `(0:4 bbox, 4:67 screen landmarks, 67:130 world landmarks, 130 handedness, 131 confidence)`.

> **Optimization for Edge Latency:** In `MediaPipeHandsBackend.detect()`, frames wider than `640 px` are bilinearly downsampled to `width = 640` prior to inference (`sub-20 ms` target), then normalized coordinates are scaled back cleanly to original pixel resolution.

### 2.3 Pre-Inference Neural Gating: C5 Optical Quality Gate (`quality_gate.py`)

Before trusting neural landmark predictions or feeding values into downstream ML classifiers, `evaluate_quality_gate` rejects adversarial/out-of-distribution visual frames against configurable thresholds in `config/chiron_thresholds.yaml`:

- **Photometric Luminance Gate:** Mean frame intensity (luma) must satisfy $55.0 \le \mu_{\text{luma}} \le 245.0$, preventing under-exposed shadow noise or specular saturation.
- **Spatial Sharpness (Focus Blur Gate):** Variance of the $3 \times 3$ Laplacian filter $\text{Var}(\nabla^2 I_{\text{gray}}) \ge 35.0$ (if optical blur score falls below `35.0`, landmarks jitter artificially).
- **Inter-Frame Motion Gate:** Uses `estimate_frame_motion_px` — preferentially Euclidean displacement of detected face centers $\|\mathbf{c}_t - \mathbf{c}_{t-1}\|_2$, or mean absolute pixel luminance delta when centers are absent — requiring $\Delta_{\text{motion}} \le 12.0\text{ px/frame}$.
- **Canonical Pose Envelope:** Rejects extreme out-of-plane head rotations where 2D eye/mouth ratios foreshorten nonlinearly: $|\text{yaw}| \le 20.0^\circ$, $|\text{pitch}| \le 25.0^\circ$ (or $\max(45^\circ, \text{max\_pitch})$ inside continuous alertness tracking), $|\text{roll}| \le 18.0^\circ$, and detector confidence $\ge 0.70$.

---

## 3. Tier 2: Physics-Informed Signal Processing & Feature Extraction

Chiron bridges clinical biomedical transducers and ML classifiers using mathematically rigorous, **sampling-rate-invariant** feature transformations. Rate invariance is essential because benchmark training datasets (`WESAD`: `700 Hz` ECG, `64 Hz` BVP, `4 Hz` Temp, `32 Hz` ACC) operate at completely different physical frequencies from the Raspberry Pi wrist workstation (`125 Hz` ECG, `100 Hz` MAX30102, `5 Hz` Temp, `100 Hz` MPU6050).

### 3.1 Geometric Vision Features (`C1`, `C2`, `C3` -> `x_fatigue in R^7`)

Every valid frame yields scalar geometric invariants from the 468-point facial mesh (`src/chiron/camera/face_metrics.py`), aggregated over a `30.0 s` window (`sample_fps = 5.0` during UTA-RLDD feature extraction; continuous live frames during deployment):

1. **Eye Aspect Ratio (`ear` — C1):** Using left eye indices `(33, 160, 158, 133, 153, 144)` and right eye indices `(362, 385, 387, 263, 373, 380)` ordered `[p0: outer, p1: upper1, p2: upper2, p3: inner, p4: lower2, p5: lower1]`:

$$\text{EAR} = \text{clip}\left(\frac{\|\mathbf{p}_1 - \mathbf{p}_5\|_2 + \|\mathbf{p}_2 - \mathbf{p}_4\|_2}{2.0 \cdot \|\mathbf{p}_0 - \mathbf{p}_3\|_2},\; 0.0,\; 1.0\right)$$

2. **PERCLOS (`perclos_pct` — C1):** Percentage of valid frames in the window where averaged binocular $\text{EAR} < \tau_{\text{EAR}} = 0.19$:

$$\text{PERCLOS} = \frac{100.0}{N_{\text{valid}}} \sum_{t=1}^{N_{\text{valid}}} \mathbb{I}(\text{EAR}_t < 0.19)$$

3. **Blink Rate (`blink_rate_bpm` — C1):** A finite-state closure machine tracks contiguous $\text{EAR} < 0.19$ episodes. Any episode with duration $\Delta t_{\text{closed}} \in [0.04\text{ s}, 0.75\text{ s}]$ registers as a physiological blink (rejecting single-frame glitches $< 40\text{ ms}$ and sustained micro-sleeps $> 750\text{ ms}$), scaled to $\text{blinks/min} = \frac{60 \cdot N_{\text{blinks}}}{\max(1.0, T_{\text{elapsed}})}$.

4. **Mouth Aspect Ratio & Sustained Yawn Count (`mar`, `yawn_count` — C2):** Over outer mouth indices `(61, 81, 13, 311, 291, 402, 14, 178)`:

$$\text{MAR} = \text{clip}\left(\frac{\|\mathbf{p}_1 - \mathbf{p}_7\|_2 + \|\mathbf{p}_2 - \mathbf{p}_6\|_2 + \|\mathbf{p}_3 - \mathbf{p}_5\|_2}{3.0 \cdot \|\mathbf{p}_0 - \mathbf{p}_4\|_2},\; 0.0,\; 2.0\right)$$

A discrete yawn is counted **only once per episode** when $\text{MAR} \ge 0.65$ persists continuously for $\ge 1.0\text{ s}$ (suppressing brief speech articulation spikes).

5. **3D Head Pitch & Jaw-Compensated PnP (`head_pitch_deg` — C3):** Solved via Perspective-n-Point (`cv2.SOLVEPNP_SQPNP` with `SOLVEPNP_ITERATIVE` fallback) mapping 6 facial anchors `(1: nose, 152: chin, 33: L-eye, 263: R-eye, 61: L-mouth, 291: R-mouth)` against an anatomical 3D millimeter model (`[0,0,0]`, `[0,68,16]`, `[-45,-32,24]`, `[45,-32,24]`, `[-26,27,19]`, `[26,27,19]`), followed by `cv2.Rodrigues` and `cv2.RQDecomp3x3`. Crucially, if vertical lip gap $\|\mathbf{p}_{14} - \mathbf{p}_{13}\|_2$ exceeds $0.040 \cdot \Delta_{\text{inter-ocular}}$, `compute_head_pose_and_chin_ratio` compensates chin (`-1.15 * mouth_delta_y`) and mouth corners (`-0.35 * mouth_delta_y`) so yawning does not masquerade as cervical head droop!
6. **Chin-to-Nose Perspective Ratio (`chin_nose_ratio` — C3):** Scale-invariant foreshortening metric:

$$\text{chin-nose-ratio} = \frac{\|\mathbf{p}_{\text{chin}} - \mathbf{p}_{\text{nose}}\|_2}{\max(10^{-6},\; \|\mathbf{p}_{\text{R-eye}} - \mathbf{p}_{\text{L-eye}}\|_2)}$$

### 3.2 Spectral Tremor Pipeline (C4 Camera + MPU6050 Gyroscope FFT)

In `src/chiron/ml/tremor_fft.py` and `src/chiron/camera/hands_tremor.py`, pathological surgical tremor (4–12 Hz Band: physiological stress tremor, essential tremor, fatigue-induced oscillation) is measured via two independent transducers:

- **Camera Trajectory Normalization (`extract_normalized_hand_point`):** Extracts 6 anatomical landmarks `_TRACKED_HAND_INDICES = (0: wrist, 4: thumb_tip, 8: index_tip, 12: middle_tip, 16: ring_tip, 20: pinky_tip)`, computes their mean centroid $\bar{\mathbf{p}}_t$, and divides by instantaneous palm scale $s_t = \|\mathbf{p}_9 - \mathbf{p}_0\|_2$ (middle MCP to wrist, requiring $s_t \ge 4.0\text{ px}$). Dividing by palm span makes trajectory power **invariant to hand-to-camera distance**, and variable frame timestamps are linearly interpolated onto a uniform grid (`10–60 Hz`) before FFT if `valid_ratio >= 0.50` (`>= 8` frames).
- **Hardware IMU Conversion (`MPU6050Driver`):** Reads 14 contiguous I2C bytes (`0x3B`), unpacks signed 16-bit two's-complement integers, scales by `131.0 LSB/(deg/s)` (`±250 dps` mode) and `16384.0 LSB/g` (`±2g` mode), and subtracts persisted zero-motion calibration biases (`gyro_bias_dps`, `accel_bias_g`).
- **Linear Detrending & Parseval-Normalized Hann FFT (`compute_fft_band_power`):**
  For each spatial axis $j \in \{1 \dots D\}$:
  1. Fit and subtract degree-1 linear trend (`np.polyfit(t_idx, col, 1)`) to eliminate slow intentional hand drift (< 1 Hz).
  2. Multiply by an RMS-normalized Hann window $w_{\text{RMS}}[n] = \frac{w_{\text{hann}}[n]}{\sqrt{\frac{1}{N}\sum_{k=0}^{N-1} w_{\text{hann}}[k]^2}}$ so windowing preserves exact signal variance.
  3. Zero-pad FFT length to $N_{\text{fft}} = \max(N,\; 2^{\lceil \log_2(N) \rceil})$ and compute one-sided Power Spectral Density obeying Parseval's Theorem:

$$P[k] = \frac{\alpha_k}{N \cdot N_{\text{fft}}} \left| \text{rfft}\left(x_{\text{detrend}} \odot w_{\text{RMS}}\right)[k] \right|^2, \qquad \alpha_k = \begin{cases} 1 & k \in \{0, N_{\text{fft}}/2\} \\ 2 & \text{otherwise} \end{cases}$$

  4. Sum power strictly within $f \in [4.0\text{ Hz}, 12.0\text{ Hz}]$ across all axes ($P_{\text{band}} = \sum_{j, k \in [4,12]} P_j[k]$) and normalize to $[0, 1]$ via modality full-scale references (`25.0 (deg/s)^2` for gyroscope; `0.0025 norm^2` for camera).
- **Dual-Modality Tremor Cross-Check:** `evaluate_tremor_verdict` declares **modality conflict (`UNCERTAIN`)** whenever gyroscope and valid camera disagree by more than `0.35` normalized power units, preventing silent sensor slippage or tabletop placement spoofing.

### 3.3 Electrophysiology, Oximetry & Skin Temperature (AD8232 ECG + MAX30102 + MLX90614)

- **AD8232 Single-Lead ECG via ADS1115 16-bit ADC (`0x48`, `125 Hz`, `PGA Gain = 1 -> ±4.096 V`):**
  - *Physical Voltage-to-Biopotential Transform:*
     $$V_{\text{mV}} = \frac{\left(\text{ADC}_{\text{code}} \cdot \frac{4.096}{32767.0}\right) - 1.65\text{ V}}{1.1\text{ V/mV}}$$
  - *R-Peak Detection & Time-Domain HRV (`_extract_ecg_metrics` & `ads1115_ecg.py`):* Median-centers the ECG signal, sets dynamic threshold $\tau_R = 0.50 \cdot \max(\tilde{x})$ with physiological refractory blanking $\Delta_{\min} = 0.30\text{ s}$ ($\le 200\text{ bpm}$), retains valid inter-beat intervals $\text{RR}_i \in [300\text{ ms}, 2000\text{ ms}]$, and extracts four biomarkers:
    - `ecg_rms_mv`: $\sqrt{\frac{1}{N}\sum x_i^2}$
    - `ecg_hr_bpm`: $\text{clip}(60000 / \overline{\text{RR}}, 40, 220)$
    - `ecg_hrv_rmssd_ms`: Root Mean Square of Successive Differences $\sqrt{\frac{1}{M-1}\sum_{i=1}^{M-1}(\text{RR}_{i+1} - \text{RR}_i)^2}$ (gold-standard parasympathetic vagal tone index)
    - `ecg_pnn50_pct`: $100 \times \frac{1}{M-1}\sum \mathbb{I}(|\text{RR}_{i+1} - \text{RR}_i| > 50\text{ ms})$
- **MAX30102 Pulse Oximetry (`0x57`, `100 Hz`, 18-bit Red & IR FIFO):**
  - Separates DC baseline ($\mu_{\text{IR}} \ge 5000$, $\mu_{\text{Red}} \ge 1000$) from pulsatile AC component ($\text{IR}_{\text{AC}} = \text{IR} - \mu_{\text{IR}}$).
  - Zero-pads Hann-windowed IR FFT to $N_{\text{fft}} = \max(2048, 4N)$, searches cardiac band $[0.6\text{ Hz}, 3.5\text{ Hz}]$ ($36\text{–}210\text{ bpm}$), refines peak frequency using **3-point parabolic sub-bin interpolation**:
     $$\delta = \text{clip}\left(\frac{0.5 \cdot (S[k-1] - S[k+1])}{S[k-1] - 2S[k] + S[k+1]},\; -0.5,\; 0.5\right)$$
  - Computes Beer-Lambert Modulation Ratio $R$ and empirical $\text{SpO}_2$:
     $$R = \frac{\text{RMS}(\text{Red}_{\text{AC}}) / \mu_{\text{Red}}}{\text{RMS}(\text{IR}_{\text{AC}}) / \mu_{\text{IR}}}, \qquad \text{SpO}_2 = \text{clip}\left(110.0 - 25.0 \cdot R,\; 70.0,\; 100.0\right)$$
- **MLX90614 Non-Contact IR Thermometer (`0x5A`):** Converts 16-bit RAM words via $T_{\text{C}} = 0.02 \cdot \text{RAM}_{\text{TOBJ1}} - 273.15 + \text{offset}$, yielding `temp_mean_c`, `temp_std_c`, and least-squares linear thermal cooling slope `temp_slope_c_per_s` ($^\circ\text{C/s}$, capturing sympathetic peripheral vasoconstriction during stress).

### 3.4 Optional Contactless rPPG Subspace Projection (C6: POS & CHROM)

Implemented in `src/chiron/camera/rppg.py` as an **untrained, physics-derived subspace projection** (disabled by default `rppg.enabled: false` because surgical caps, loupes, and lighting shift challenge field SNR, but benchmarked live on synthetic cardiac sequences):

- **Forehead ROI Extraction:** Targets upper $5\%\text{–}28\%$ height and central $25\%\text{–}75\%$ width of the face box (vascularized supraorbital forehead skin), spatially averaging $[R(t), G(t), B(t)]^T$ per frame.
- **Temporal Mean Normalization:** $[R_n, G_n, B_n]^T = [R/\bar{R},\; G/\bar{G},\; B/\bar{B}]^T$.
- **Plane-Orthogonal-to-Skin (POS, Wang et al. 2017):** Projects orthogonally to specular skin-tone intensity variation:

$$S_1(t) = G_n(t) - B_n(t), \qquad S_2(t) = G_n(t) + B_n(t) - 2 R_n(t)$$

$$H_{\text{POS}}(t) = S_1(t) + \frac{\sigma(S_1)}{\sigma(S_2) + 10^{-8}} S_2(t)$$

- **Chrominance-Based Method (CHROM, De Haan & Jeanne 2013):** Eliminates specular reflection via standardized skin-tone vectors:

$$X_s(t) = 3 R_n(t) - 2 G_n(t), \qquad Y_s(t) = 1.5 R_n(t) + G_n(t) - 1.5 B_n(t), \qquad H_{\text{CHROM}}(t) = X_s(t) - \frac{\sigma(X_s)}{\sigma(Y_s) + 10^{-8}} Y_s(t)$$

- **Sub-Nyquist Rejection & SNR Gate:** Applies linear detrend + 3rd-order zero-phase Butterworth bandpass (`[0.70 Hz, 3.50 Hz]` via `scipy.signal.filtfilt`), computes FFT PSD ($N_{\text{fft}} \ge 512$), evaluates in-band Signal-to-Noise Ratio ($\pm 0.15\text{ Hz}$ around fundamental vs remaining cardiac band), and requires `fps >= 8.0`, `snr_db >= 1.5 dB`, and `confidence = clip((snr_db + 3)/12, 0, 1) >= 0.35`.

---

## 4. Tier 3: Supervised ML Models, Datasets & Anti-Leakage Validation

Instead of black-box deep networks that require thousands of labeled surgical subjects, Chiron uses **regularized tree/boosting ensembles** over low-dimensional physiological manifolds ($d=7$ for fatigue, $d=12$ for stress). Why?
1. **Small-Sample Generalization:** Tabular ensembles with bounded tree depth (`max_depth` $6\text{–}14$) resist memorizing subject-specific baseline confounders far better than high-capacity neural classifiers on $N \in [15, 40]$ subjects.
2. **Inference Footprint:** Sub-$3\text{ ms}$ CPU prediction latency without GPU/NPU dependencies on Raspberry Pi 4.
3. **Zero Subject Leakage:** Every split strictly forbids frames or overlapping sliding windows from the same individual from appearing in both train and validation folds.

![Dual-Engine Performance Comparison](../docs/reports/figures/model_executive_dashboard.png)

### 4.1 Model A — UTA-RLDD Fatigue Classifier (`models/fatigue_model.joblib`, `2.45 MB`)

#### Dataset & Label Engineering
- **Source Dataset:** **UTA-RLDD** (University of Texas at Arlington Real-Life Drowsiness Dataset), processed via Google Colab (`scripts/extract_uta_rldd_colab.py`) at `sample_fps = 5.0` into non-overlapping `30.0 s` windows, keeping zero raw `.mp4` videos locally (`real_dataset_boosted`).
- **Cohort Size:** **40 distinct subjects**, **1,210 extracted geometric feature windows** (`605` Alert, `605` Drowsy in final balanced binary evaluation).
- **Input Tensor ($x_{\text{fatigue}} \in \mathbb{R}^7$):** Exact serialized schema in `fatigue_model.joblib['feature_names']`:
  `['ear', 'blink_rate_bpm', 'perclos_pct', 'mar', 'yawn_count', 'head_pitch_deg', 'chin_nose_ratio']`.
- **Automatic Task Fallback (`fatigue_pipeline.py`):** Native UTA-RLDD maps `{0: Alert, 5: Low Vigilant, 10: Drowsy}` (`{0, 1, 2}`). Because subtle intermediate drowsiness exhibits high inter-subject overlap (`target < 80%` on 3-class CV), `train_fatigue_classifier` falls back to **Binary Clinical Alertness** (`0: alert` vs `2: drowsy` -> `['alert', 'drowsy']`).

#### Exact Serialized Architecture & Hyperparameters (`fatigue_model.joblib`)
Inspected directly from `models/fatigue_model.joblib`:
- **Bundle Metadata:** `mode = "binary_alert_vs_drowsy"`, `dataset_status = "real_dataset_boosted"`, `class_names = ['alert', 'drowsy']`.
- **Scikit-Learn Pipeline (`steps=[('scaler', StandardScaler()), ('clf', VotingClassifier(..., voting='soft'))]`):**
  1. **Preprocessing (`StandardScaler`):** Zero-mean, unit-variance standardization $z_j = (x_j - \mu_j)/\sigma_j$ fit strictly inside each training fold.
  2. **Soft-Voting Ensemble (`VotingClassifier(voting='soft')`):** Averages predicted class probabilities $\hat{P}(y=1 \mid x) = \frac{1}{3}\sum_{m \in \{\text{rf}, \text{et}, \text{hgb}\}} P_m(y=1 \mid z)$ across three structurally diverse base learners:
     - **`rf` — `RandomForestClassifier`:** `n_estimators=300`, `max_depth=14`, `min_samples_leaf=2`, `class_weight='balanced'`, `random_state=42` (axis-aligned bootstrap bagging).
     - **`et` — `ExtraTreesClassifier`:** `n_estimators=300`, `max_depth=14`, `min_samples_leaf=2`, `class_weight='balanced'`, `random_state=42` (randomized split thresholds for smoother decision boundaries).
     - **`hgb` — `HistGradientBoostingClassifier`:** `max_iter=250`, `l2_regularization=2.0`, `random_state=42` (histogrammed gradient-boosted residual trees correcting boundary errors made by bagging trees).

#### Subject-Independent Validation & Ablation Impact

Cross-validation uses **5-Fold `StratifiedGroupKFold`** grouped strictly by `subject_id` (8 unseen subjects per fold):

| Fold / Comparison | Subjects | Accuracy | Recall / Sensitivity | F1-Score | FNR (Miss Rate) |
| :--- | ---: | ---: | ---: | ---: | ---: |
| **Baseline (Single Estimator)** | 40 | 63.50% | 59.78% | 59.57% | 29.09% |
| **Boosted Fold 1** | 8 | 79.1% | 81.3% | 79.8% | — |
| **Boosted Fold 2** | 8 | 83.3% | 85.0% | 83.9% | — |
| **Boosted Fold 3** | 8 | 87.3% | 89.2% | 87.7% | — |
| **Boosted Fold 4** | 8 | 84.2% | 86.1% | 84.6% | — |
| **Boosted Fold 5** | 8 | 83.9% | 85.4% | 84.4% | — |
| **Boosted 5-Fold CV Mean** | **40** | **83.56%** | **87.60%** | **84.26%** | **12.40%** |
| **Boosted Hold-Out Evaluation** | **40 (1,210 win)** | **84.63%** | **86.94%** | **84.98%** | **13.06%** |

- **Confusion Counts (1,210 windows):** True Alert = `498` (`82.31%` specificity), False Alarm = `107` (`17.7%`), True Drowsy = `526` (`86.94%` recall), Missed Drowsy = `79` (`13.06%` FNR).
- **Discrimination:** `ROC AUC = 0.912`, `PR Average Precision = 0.906`, inference latency `< 1.5 ms`.
- **Ablation Gain:** Moving from baseline to the RF+ET+HGB soft-voting ensemble delivered **+21.13 pp accuracy**, **+27.16 pp recall**, and cut False Negative Rate by **55.1% relative** (`29.09% -> 13.06%`).

![Fatigue Confusion Matrix and 5-Fold CV](../docs/reports/figures/fatigue_confusion_matrix.png)

![Fatigue CV Folds and Ablation Metric Comparison](../docs/reports/figures/fatigue_metric_comparison.png)

#### Exact Learned Feature Importances (Gini / Impurity Reduction)

Directly queried from the serialized `rf` and `et` estimators inside `models/fatigue_model.joblib`:

| Feature (`FATIGUE_FEATURE_COLUMNS`) | RF Importance | ExtraTrees Importance | Ensemble Mean Share | Physiological Interpretation |
| :--- | ---: | ---: | ---: | :--- |
| `perclos_pct` | 0.4001 | 0.4719 | **43.60%** | Dominant slow-closure drowsiness biomarker (`EAR < 0.19`) |
| `ear` | 0.2350 | 0.1965 | **21.58%** | Mean aperture across 30s window |
| `blink_rate_bpm` | 0.1035 | 0.1518 | **12.77%** | Compensatory or slowed blink frequency shifts |
| `head_pitch_deg` | 0.1028 | 0.0655 | **8.42%** | Forward cervical nodding / micro-sleep droop |
| `chin_nose_ratio` | 0.0879 | 0.0591 | **7.35%** | 2D scale-invariant pitch foreshortening |
| `mar` | 0.0684 | 0.0443 | **5.64%** | Sustained mouth-opening aperture |
| `yawn_count` | 0.0023 | 0.0108 | **0.66%** | Sparse discrete yawn events (> 1.0 s) |

![Fatigue Feature Importance and ROC/PR Curves](../docs/reports/figures/fatigue_roc_pr_curves.png)

#### Physiological Alert Guardrail in Production Inference (`fatigue_inference.py`)
To prevent borderline single-feature noise (e.g., squinting under bright surgical overhead LEDs) from misclassifying a demonstrably alert surgeon, `FatigueClassifier.predict` applies an explicit domain-knowledge post-prediction safety clamp:

- Computes `is_physiologically_alert` when `ear >= 0.22`, `perclos_pct < 15.0%`, `yawn_count < 2`, and `not _is_head_droop(...)` (`head_pitch_deg < 18.0` and `chin_nose_ratio > 0.70`).
- When all four alert conditions hold simultaneously, `fatigue_prob` is clamped via `min(fatigue_prob, 0.25)` so status resolves safely to `OK` while preserving underlying feature explainability vectors (`top_contributors = _explain_features(...)`).
- If the `.joblib` model file is absent, an offline deterministic heuristic (`0.40 * perclos_norm + 0.30 * ear_deficit + 0.20 * min(1, yawns/4) + 0.10 * droop_score`) runs seamlessly.

---

### 4.2 Model B — WESAD Autonomic Stress Classifier (`models/stress_model.joblib`, `552 KB`)

#### Dataset, Sliding Windows & Cross-Device Alignment
- **Source Dataset:** **WESAD** (Wearable Stress and Affect Detection, Schmidt et al., 2018) across **15 valid subjects** (`S2`–`S17`, excluding `S12` absent in the public release), recorded simultaneously with a chest **RespiBAN** (`ECG 700 Hz`, `label 700 Hz`) and wrist **Empatica E4** (`BVP 64 Hz`, `TEMP 4 Hz`, `ACC 32 Hz` scaled from raw $1/64\text{ g}$ units).
- **Windowing & Anti-Contamination Filtering (`load_wesad_subject_features`):**
  - Sliding window duration $W = 30.0\text{ s}$, stride $S = 15.0\text{ s}$ ($50\%$ overlap).
  - Evaluates label purity within each window and **drops any transitional or ambiguous window** whose dominant ground-truth class fraction $< 0.80$ (`min_label_purity = 0.80`).
  - Maps WESAD protocol labels `{1: Baseline, 3: Amusement} -> 0 (non_stress)` and `{2: TSST Stress} -> 1 (stress)`, yielding **`2,151` clean feature windows** (`1,507` Non-Stress, `644` Stress -> `29.9%` positive class prevalence).

#### Exact Serialized Input Tensor ($x_{\text{stress}} \in \mathbb{R}^{12}$) & Architecture
Inspected directly from `models/stress_model.joblib`:
- **12 Rate-Invariant Features (`STRESS_FEATURE_COLUMNS`):**
  - *Optical BVP / MAX30102 Domain:* `hr_bpm_est` (autocorrelation/FFT peak HR), `hrv_sdnn_ms` (beat-interval SDNN), `bvp_ac_rms_norm` (pulsatile amplitude normalized by `max(std, mean)`).
  - *Chest ECG / AD8232 Domain:* `ecg_rms_mv`, `ecg_hr_bpm`, `ecg_hrv_rmssd_ms`, `ecg_pnn50_pct`.
  - *Skin Temperature / MLX90614 Domain:* `temp_mean_c`, `temp_std_c`, `temp_slope_c_per_s`.
  - *Somatic Accelerometer / MPU6050 Domain:* `acc_mag_mean_g` ($\|\mathbf{a}\|_2$ mean), `acc_mag_std_g` (3-axis vector magnitude standard deviation).
- **LOSO Model Selection (`select_best_loso_candidate`):** Evaluates three candidate families via strict **Leave-One-Subject-Out (15-fold `LeaveOneGroupOut`)** CV, breaking ties by minimizing False Negative Rate (missed acute stress) and maximizing accuracy (`models/stress_model.joblib['loso_candidates']`):

| Candidate Model | Hyperparameters | LOSO Accuracy | LOSO FNR (Miss Rate) | Selection |
| :--- | :--- | ---: | ---: | :--- |
| `logistic_regression` | `StandardScaler` + `LogisticRegression(C=1.0, max_iter=1500, class_weight='balanced')` | 79.82% | 22.98% | Rejected |
| `hist_gradient_boosting` | `HistGradientBoostingClassifier(max_iter=150, lr=0.06, max_leaf_nodes=31, min_samples_leaf=10)` | 84.24% | 23.91% | Rejected |
| **`random_forest`** | **`RandomForestClassifier(n_estimators=160, max_depth=8, min_samples_leaf=3, class_weight='balanced_subsample', random_state=42)`** | **86.42%** | **18.48%** | **SELECTED** |

> **Architectural Clarification on Modality Scope:** Notice an important implementation distinction between the clinical analytics visual script (`generate_model_visualizations.py`, which plots a 5-modality conceptual summary including EDA) and the serialized production model (`stress_model.joblib` + `stress_pipeline.py`). Because a surgeon scrubbing into an operating room does not wear palmar GSR/EDA electrodes, **Chiron intentionally omits WESAD's wrist EDA channel** from `STRESS_FEATURE_COLUMNS` and trains strictly on the **12 features from the 4 sensors actually deployed on the hardware workstation** (AD8232 ECG + MAX30102 BVP + MLX90614 Skin Temp + MPU6050 ACC).

#### Exact Serialized Feature & Modality Importances (`stress_model.joblib`)
Aggregating the true `feature_importances_` vector extracted directly from `stress_model.joblib`:

| Physical Modality | Exact Features Included | Modality Sum | Top Single Feature |
| :--- | :--- | ---: | :--- |
| **Chest ECG (AD8232)** | `ecg_hr_bpm` (0.3145), `ecg_rms_mv` (0.1333), `ecg_pnn50_pct` (0.0434), `ecg_hrv_rmssd_ms` (0.0380) | **52.92%** | `ecg_hr_bpm` (**31.45%**) |
| **Skin Temperature (MLX90614)** | `temp_mean_c` (0.1621), `temp_slope_c_per_s` (0.1039), `temp_std_c` (0.0117) | **27.77%** | `temp_mean_c` (**16.21%**) |
| **Somatic Motion (MPU6050 ACC)** | `acc_mag_std_g` (0.1030), `acc_mag_mean_g` (0.0388) | **14.18%** | `acc_mag_std_g` (**10.30%**) |
| **Optical Pulse (MAX30102 BVP)** | `hr_bpm_est` (0.0260), `hrv_sdnn_ms` (0.0193), `bvp_ac_rms_norm` (0.0061) | **5.14%** | `hr_bpm_est` (**2.60%**) |

#### Stress Classifier Clinical Metrics & Per-Subject LOSO Generalization

- **Binary Triage (2,151 LOSO hold-out windows):** Accuracy = **86.42%** (`1,334` True Non-Stress, `173` False Alarms -> `88.52%` specificity; `525` True Stress, `119` Missed Stress -> `81.52%` stress recall / `18.48%` FNR), Macro Recall = **85.02%**, Macro F1 = **84.19%**, Macro Precision = **83.51%**, **ROC AUC = 0.924**, **PR AP = 0.897**, inference latency `< 3.0 ms`.
- **3-Class Diagnostic Benchmark (`Baseline` vs `TSST Stress` vs `Amusement`):** `84.61%` accuracy (`1,820 / 2,151`), Macro F1 = `82.85%`.
- **Stress Probability Calibration (`stress_inference.py`):** Predicts $P(\text{stress} \mid x_s)$ and assigns `OK` if $P < 0.55$, `WARN` if $0.55 \le P < 0.75$, and `FAIL` if $P \ge 0.75$ (with `ecg_hrv_rmssd_ms` heuristic fallback if serialized artifact is unavailable: `<= 25 ms -> FAIL (0.85)`, `<= 42 ms -> WARN (0.62)`, `> 42 ms -> OK (0.18)`).

![Stress Binary Confusion Matrix](../docs/reports/figures/stress_confusion_matrix.png)

![Stress LOSO 15-Subject Distribution](../docs/reports/figures/stress_loso_distribution.png)

![Stress ROC and PR Curves](../docs/reports/figures/stress_roc_pr_curves.png)

---

## 5. Tier 4: Multimodal Late Fusion, Hard Safety Overrides & Escalation Policy

Because physiological stress, cardiac distress, fatigue, and essential hand tremor manifest in orthogonal failure modes, Chiron never averages raw sensor streams before decision logic. Instead, `src/chiron/fusion/fusion_engine.py` implements **severity-calibrated late decision fusion with non-compensatory clinical safety overrides**.

### 5.1 Signal-Level Status Assignment Rules

1. **Fatigue Verdict (`evaluate_fatigue_verdict`):** Combines `FatiguePrediction` with raw `EyeAlertnessFeatures`:

   - **FAIL:** $\text{PERCLOS} \ge 30.0\%$ OR `yawn_count >= 4` OR `ml_status == FAIL` (`prob >= 0.75`).
   - **WARN:** $\text{PERCLOS} \ge 15.0\%$ OR `yawn_count >= 2` OR `head_pitch >= 18.0°` OR `chin_nose_ratio <= 0.70` OR `ml_status == WARN` (`prob >= 0.55`).
   - *(Note: On strong `perclos >= 30` or `yawns >= 4` breaches without an alert override, verdict score reflects at least `0.85` even if the ML classifier leaned optimistic.)*

2. **Stress Verdict (`evaluate_stress_verdict`):** Combines `StressPrediction` with `avg_vitals.ecg_hrv_ms`:

   - **FAIL:** `ml_status == FAIL` ($P(\text{stress}) \ge 0.75$) AND `ecg_hrv_ms <= 25.0 ms`; OR severe autonomic collapse where `ecg_hrv_ms <= 20.0 ms` independently.
   - **WARN:** `ml_status in (WARN, FAIL)` OR `ecg_hrv_ms <= 42.0 ms`.

3. **Vitals Verdict (`evaluate_vitals_verdict`):** Deterministic clinical bounds from `config/chiron_thresholds.yaml` + optional C6 rPPG check:

   - **FAIL (`0.95`):** $\text{HR} \ge 115\text{ bpm}$ OR $\text{HR} \le 45\text{ bpm}$ OR $\text{SpO}_2 < 92.0\%$ OR $T_{\text{skin}} \ge 37.8^\circ\text{C}$ OR $T_{\text{skin}} \le 29.0^\circ\text{C}$.
   - **UNCERTAIN (`0.45`):** C6 camera rPPG disagrees with MAX30102 by $> 12.0\text{ bpm}$, OR any I2C driver reported `quality_ok == False` during live health verification.
   - **WARN (`0.58`):** $\text{HR} \ge 100\text{ bpm}$ OR $\text{HR} \le 50\text{ bpm}$ OR $\text{SpO}_2 < 95.0\%$ OR $T_{\text{skin}} \ge 37.2^\circ\text{C}$.
   - **OK (`0.05`):** Within nominal physiological bounds.

4. **Tremor Verdict (`evaluate_tremor_verdict`):**

   - **UNCERTAIN (`0.45`):** Invalid IMU window, OR dual-modality conflict (`|gyro_power - cam_power| > 0.35` when camera valid).
   - **FAIL (`0.92`):** `gyro_power > 0.20` (and corroborated if camera is valid, or above `0.20` primary IMU bound).
   - **WARN (`0.58`):** `gyro_power >= 0.12` OR `cam_power >= 0.15`.
   - **OK (`0.05`):** Within microsurgical steadiness tolerance.

### 5.2 Verdict-to-Risk Calibration & Convex Composite Score

For ML-backed fatigue and stress verdicts, raw probabilities are calibrated onto unified risk bands before fusion:

$$S_{\text{ML}}(\text{status}, p) = \begin{cases} \max(0.85,\; p) & \text{if status} = \text{FAIL} \\ \text{clip}(p,\; 0.50,\; 0.74) & \text{if status} = \text{WARN} \\ 0.45 & \text{if status} \in \{\text{UNCERTAIN}, \text{MISSING}\} \\ \min(0.30,\; p) & \text{if status} = \text{OK} \end{cases}$$

The global composite risk score is the weighted linear combination:

$$S_{\text{composite}} = 0.30 \cdot S_{\text{fatigue}} + 0.20 \cdot S_{\text{stress}} + 0.25 \cdot S_{\text{vitals}} + 0.25 \cdot S_{\text{tremor}} \in [0, 1]$$

### 5.3 Non-Compensatory Hard Safety Overrides

Linear averaging alone is unsafe in medicine because a severely hypoxic surgeon ($\text{SpO}_2 = 89\%$, $S_{\text{vitals}} = 0.95$) with calm posture and no tremor would otherwise average to a low composite score ($0.25 \times 0.95 + \dots \approx 0.28 < 0.35$)! Chiron prevents compensation via strict logical disjunction gates:

- **`UNFIT` (`ReadinessState.UNFIT`):** Triggered immediately if ANY of:
  1. $S_{\text{composite}} \ge 0.65$, OR
  2. `critical_vitals_breach` (`vitals.status == FAIL`), OR
  3. `critical_tremor_breach` (`tremor.status == FAIL`), OR
  4. `critical_fatigue_breach` (`fatigue.status == FAIL`).
- **`CAUTION` (`ReadinessState.CAUTION`):** Triggered if not `UNFIT` and ANY of:
  1. $S_{\text{composite}} \ge 0.35$, OR
  2. Any subsystem returned `WARN` or `FAIL`, OR
  3. At least one subsystem returned `UNCERTAIN` or `MISSING`.
- **`READY` (`ReadinessState.READY`):** Only when $S_{\text{composite}} < 0.35$ AND all four modalities returned crisp `OK`.

### 5.4 Clinical Response & Replacement Policy (`response_policy.py`)

When `UNFIT` or `CAUTION` occurs, `apply_response_policy` deterministically schedules operational safeguards without manual delay:
- **`CAUTION`:** Schedules `cooldown_sec = 900 s` (`15 min` mandatory rest before retest).
- **`UNFIT` (`select_replacement_surgeon`):** Scans active surgical roster, excludes the unfit surgeon, filters candidates with `status == "READY"` and `recent_fatigue_score < 0.50`, prioritizes exact surgical specialty match (`specialty == surgeon_specialty`), sorts ascending by `(recent_fatigue_score, last_shift_end_asc)`, assigns `replacement_surgeon_id`, sets `supervisor_notified = True`, and enqueues an idempotent alert into SQLite-backed `OfflineSyncQueue` for Firebase Firestore synchronization.

---

## 6. Runtime Execution & Edge Engineering Architecture

During a live screening session (`src/chiron/api/screening_runner.py`), Chiron orchestrates concurrent async tasks and thread-locked hardware access within a strict `<= 90 s` budget:

1. **Startup Pre-Warm (`warmup_vision_backends`):** Initializes `MediaPipeFaceMeshBackend` (with CPU compatibility probing -> `OpenCVFaceBackend` YuNet/Haar fallback) and `MediaPipeHandsBackend` off the FastAPI event loop using a `64 x 64 x 3` dummy frame under `vision_lock`.
2. **Stage 1 — `QUALITY_GATE`:** Polls camera frames and C5 Quality Gate until lighting, sharpness, motion, face presence, and orientation satisfy thresholds.
3. **Stage 2 — `BASELINE` (`30.0 s` nominal):** Acquires synchronized `VitalsReading` samples (`MAX30102` + `MLX90614` + `AD8232`), collects accelerometer samples (`MPU6050`), updates live face telemetry every 4th step, constructs rate-aligned physiological windows (`10 s` cardiac waveform + `30 s` temp/acc arrays), and invokes `stress_clf.predict_from_windows(...)`.
4. **Stage 3 — `TREMOR` (`20.0 s` nominal):** Executes **parallel bimodal acquisition** via `asyncio.gather`:
   - Camera coroutine captures frames at ~`25 Hz` target pacing and runs `OpenCVHandBackend` (`MPPalmDet` + `MPHandPose`) or `MediaPipeHandsBackend` incrementally (`_PrecomputedHandBackend` avoids re-running inference post-capture).
   - Threadpool worker captures an `(N, 3)` `MPU6050` gyroscope burst at `100.0 Hz`.
   - `HandsTremorPipeline` computes dual-modality Parseval `4–12 Hz` PSD power and cross-checks agreement.
5. **Stage 4 — `ALERTNESS` (`30.0 s` nominal):** Re-verifies C5 Quality Gate, tracks `FaceAlertnessPipeline` at `12 Hz` (`20 Hz` if `rppg.enabled`) to accumulate `EyeAlertnessFeatures` (`EAR`, `PERCLOS`, blinks, `MAR`, yawns, `SQPNP` pitch, chin-nose ratio), runs `fatigue_clf.predict(...)`, evaluates optional C6 rPPG cross-check (`_extract_rppg_hr_from_frames`), checks hardware `quality_ok` flags across all drivers, fuses all verdicts via `fuse_screening_signals(...)`, and executes `apply_response_policy(...)`.

---

## 7. Complete Architecture Inventory & Verification Reference

| Layer / Module | Exact Source Path | ML / DL / Mathematical Role |
| :--- | :--- | :--- |
| **Config Ground Truth** | `config/chiron_thresholds.yaml`, `config/hardware_pins.yaml` | Sampling rates, CV thresholds, physiological cutoffs, fusion weights |
| **Face Perception (DL/CV)** | `src/chiron/camera/face_metrics.py` | FaceLandmarker Task, YuNet ONNX, Haar Cascade, EAR/MAR, `SQPNP` 3D pose, `EyeAlertnessTracker` |
| **Hand Perception (DL/CV)** | `src/chiron/camera/hands_tremor.py`, `mp_palmdet.py`, `mp_handpose.py` | HandLandmarker Task, BlazePalm ONNX, HandPose ONNX (21x3 affine-aligned), palm-normalized trajectory |
| **Optical Gating & rPPG** | `src/chiron/camera/quality_gate.py`, `src/chiron/camera/rppg.py` | C5 Laplacian/luma/motion/pose gate; C6 POS & CHROM cardiac subspace projection |
| **Spectral Tremor DSP** | `src/chiron/ml/tremor_fft.py` | Linear detrend, RMS-normalized Hann window, one-sided Parseval FFT PSD (`4–12 Hz`) |
| **Biomedical I2C Drivers** | `src/chiron/sensors/ads1115_ecg.py`, `max30102.py`, `mpu6050.py`, `mlx90614.py` | ADS1115 ECG R-peak HRV, MAX30102 parabolic FFT HR + Beer-Lambert SpO2, MPU6050 bias-calibrated IMU, MLX90614 IR temp |
| **Fatigue Training & Inf.** | `src/chiron/ml/fatigue_pipeline.py`, `fatigue_inference.py`, `scripts/train_fatigue.py` | UTA-RLDD `StratifiedGroupKFold`, `StandardScaler + VotingClassifier(RF+ET+HGB)`, physiological alert clamp |
| **Stress Training & Inf.** | `src/chiron/ml/stress_pipeline.py`, `stress_inference.py`, `scripts/train_stress.py` | WESAD `LOSO` 15-subject windowing (`30 s / 15 s`), `RandomForestClassifier(160, depth=8)`, heuristic fallback |
| **Evaluation Metrics** | `src/chiron/ml/evaluation.py` | Accuracy, macro P/R/F1, clinical FNR ($\text{FN}/(\text{TP}+\text{FN})$), Markdown reporting |
| **Late Fusion & Policy** | `src/chiron/fusion/fusion_engine.py`, `src/chiron/fusion/response_policy.py` | `0.30/0.20/0.25/0.25` risk fusion, hard overrides, 900s cooldown, specialty-aware roster replacement |
| **Session Orchestrator** | `src/chiron/api/screening_runner.py` | Async `<= 90 s` state machine, thread-locked vision/I2C execution, `OfflineSyncQueue` telemetry |

### Reproducible Training, Analytics & Verification Commands

```bash
# Run full unit & integration verification suites
python -m pytest tests/unit tests/integration -v

# Re-train & evaluate UTA-RLDD Fatigue classifier (from extracted CSV)
python scripts/train_fatigue.py --features-csv datasets/processed/uta_rldd_features.csv

# Re-train & evaluate WESAD Stress classifier (15-subject LOSO)
python scripts/train_stress.py --features-csv datasets/processed/wesad_features.csv

# Regenerate all benchmark figures & analytics summaries
python scripts/generate_model_visualizations.py
```
