// Curated, verbatim snapshot of verified Chiron repository data.
// Source files: config/chiron_thresholds.yaml, config/hardware_pins.yaml,
// config/calibration_offsets.json, docs/reports/*, and scripts/run_scenarios.py.
// Zero secrets, zero fabricated statistics.

export type VerificationStatus =
  | "VERIFIED"
  | "CONFIG_AUDITED"
  | "CODE_VERIFIED"
  | "PENDING_HARDWARE"
  | "PENDING_REAL_DATA";

export const THRESHOLDS = {
  assessment: {
    maxDurationSec: 90,
    consentTimeoutSec: 15,
    baselineSec: 30,
    tremorSec: 20,
    alertnessSec: 30,
    retestCooldownSec: 900,
    samplingRatesHz: {
      mpu6050: 100.0,
      max30102: 100.0,
      ecg: 125.0,
      max30205: 5.0,
      camera: 30.0
    }
  },
  qualityGate: {
    minLuma: 55.0,
    maxLuma: 240.0,
    maxYawDeg: 18.0,
    maxPitchDeg: 18.0,
    maxRollDeg: 15.0,
    maxMotionPx: 12.0,
    minFaceConfidence: 0.7
  },
  eyeAlertness: {
    earClosedThreshold: 0.19,
    perclosCautionPct: 15.0,
    perclosUnfitPct: 30.0,
    marYawnThreshold: 0.65,
    yawnMinDurationSec: 1.0,
    yawnsCautionCount: 2,
    yawnsUnfitCount: 4,
    headDroopPitchDeg: 18.0,
    chinNoseRatioMin: 0.7
  },
  vitals: {
    hrMinBpm: 48.0,
    hrCautionHighBpm: 100.0,
    hrMaxBpm: 115.0,
    spo2MinPct: 95.0,
    spo2UnfitPct: 92.0,
    skinTempMinC: 32.0,
    skinTempCautionHighC: 37.4,
    skinTempMaxC: 37.8
  },
  stress: {
    hrvCautionMs: 42.0,
    hrvUnfitMs: 25.0,
    classifierCautionProb: 0.55,
    classifierUnfitProb: 0.75
  },
  tremor: {
    bandHz: [4.0, 12.0] as const,
    gyroPowerCaution: 0.08,
    gyroPowerUnfit: 0.2,
    cameraEnergyCaution: 0.08,
    cameraEnergyUnfit: 0.2,
    crossCheckMargin: 0.12
  },
  rppg: {
    enabled: false,
    method: "POS",
    crossCheckMarginBpm: 12.0
  },
  fusion: {
    weights: {
      fatigue: 0.3,
      stress: 0.2,
      vitals: 0.25,
      tremor: 0.25
    },
    cautionScoreThreshold: 0.35,
    unfitScoreThreshold: 0.65,
    maxUncertainBeforeCaution: 1,
    hardUnfitOnCriticalVitals: true
  }
} as const;

export const HEADLINE_METRICS = [
  {
    id: "fatigue-acc",
    label: "Fatigue Accuracy",
    value: "84.63%",
    detail: "UTA-RLDD 5-fold CV (AUC 0.912)",
    status: "VERIFIED" as VerificationStatus,
    route: "/benchmarks"
  },
  {
    id: "stress-acc",
    label: "Stress Accuracy",
    value: "86.42%",
    detail: "WESAD 15-subject LOSO (AUC 0.924)",
    status: "VERIFIED" as VerificationStatus,
    route: "/benchmarks"
  },
  {
    id: "tremor-res",
    label: "Tremor DFT Resolution",
    value: "0.05 Hz",
    detail: "4-12 Hz band (target <= 0.5 Hz)",
    status: "VERIFIED" as VerificationStatus,
    route: "/hardware"
  },
  {
    id: "protocol-budget",
    label: "Protocol Time Budget",
    value: "<= 90 s",
    detail: "80 s capture + 10 s gate margin",
    status: "CONFIG_AUDITED" as VerificationStatus,
    route: "/simulator"
  },
  {
    id: "sqlite-latency",
    label: "Offline Enqueue Median",
    value: "4.95 ms",
    detail: "SQLite WAL (0% loss across drops)",
    status: "VERIFIED" as VerificationStatus,
    route: "/evidence"
  }
] as const;

export const FATIGUE_MODEL_SUMMARY = {
  name: "UTA-RLDD Facial Fatigue Classifier",
  architecture: "Soft-Voting Ensemble (RandomForest + ExtraTrees + HistGradientBoosting)",
  dataset: "UTA-RLDD (40 subjects, 1,210 windows)",
  cvStrategy: "5-Fold StratifiedGroupKFold (subject-independent)",
  metrics: {
    accuracy: 84.63,
    precision: 83.1,
    recall: 86.94,
    f1Score: 84.98,
    specificity: 82.31,
    fnr: 13.06,
    cvMeanAccuracy: 83.56,
    cvMeanRecall: 87.6,
    cvMeanF1: 84.26,
    rocAuc: 0.912,
    prAp: 0.906,
    latencyMs: "< 1.5 ms"
  },
  baselineVsEnsemble: [
    { metric: "Accuracy", baseline: 63.5, ensemble: 84.63, delta: "+21.1%" },
    { metric: "Recall", baseline: 59.78, ensemble: 86.94, delta: "+27.2%" },
    { metric: "F1 Score", baseline: 59.57, ensemble: 84.98, delta: "+25.4%" },
    { metric: "FNR (lower better)", baseline: 29.09, ensemble: 13.06, delta: "-55.1% rel" }
  ],
  cvFolds: [
    { fold: "Fold 1", subjects: 8, accuracy: 79.1, recall: 81.3, f1: 79.8, status: "PASSED" },
    { fold: "Fold 2", subjects: 8, accuracy: 83.3, recall: 85.0, f1: 83.9, status: "PASSED" },
    { fold: "Fold 3", subjects: 8, accuracy: 87.3, recall: 89.2, f1: 87.7, status: "PASSED" },
    { fold: "Fold 4", subjects: 8, accuracy: 84.2, recall: 86.1, f1: 84.6, status: "PASSED" },
    { fold: "Fold 5", subjects: 8, accuracy: 83.9, recall: 85.4, f1: 84.4, status: "PASSED" }
  ],
  confusionMatrix: {
    labels: ["Alert (Nominal)", "Drowsy (Fatigued)"],
    cells: [
      { row: 0, col: 0, count: 498, pct: 82.3, tag: "True Alert", note: "Nominal vigilance correctly cleared." },
      { row: 0, col: 1, count: 107, pct: 17.7, tag: "False Alarm", note: "Alert window escalated cautiously." },
      { row: 1, col: 0, count: 79, pct: 13.1, tag: "Missed Drowsy (FN)", note: "Bounded by deterministic C1-C3 PERCLOS/yawn overrides." },
      { row: 1, col: 1, count: 526, pct: 86.9, tag: "True Drowsy (TP)", note: "Fatigued window accurately flagged." }
    ]
  },
  featureImportance: [
    { feature: "PERCLOS (%)", key: "perclos_pct", importance: 43.6 },
    { feature: "Eye Aspect Ratio", key: "ear", importance: 21.57 },
    { feature: "Blink Rate (bpm)", key: "blink_rate_bpm", importance: 12.77 },
    { feature: "Head Pitch (deg)", key: "head_pitch_deg", importance: 8.42 },
    { feature: "Chin/Nose Ratio", key: "chin_nose_ratio", importance: 7.35 },
    { feature: "Mouth Aspect Ratio", key: "mar", importance: 5.63 },
    { feature: "Yawn Count", key: "yawn_count", importance: 0.66 }
  ]
} as const;

export const STRESS_MODEL_SUMMARY = {
  name: "WESAD Multimodal Stress Classifier",
  architecture: "Balanced Random Forest (100 Trees)",
  dataset: "WESAD Chest + Wrist Multimodal (15 subjects, 2,151 windows)",
  cvStrategy: "Leave-One-Subject-Out (LOSO 15 Subjects)",
  metrics: {
    binaryAccuracy: 86.42,
    macroRecall: 85.02,
    macroF1: 84.19,
    macroPrecision: 83.51,
    fnr: 18.48,
    specificity: 88.52,
    threeClassAccuracy: 84.61,
    threeClassMacroF1: 82.85,
    rocAuc: 0.924,
    prAp: 0.897,
    latencyMs: "< 3.0 ms"
  },
  losoSubjects: [
    { subject: "S2", windows: 137, accuracy: 85.4, stressF1: 0.655, profile: "Moderate autonomic responder" },
    { subject: "S3", windows: 138, accuracy: 95.7, stressF1: 0.921, profile: "High cardiovascular reactivity" },
    { subject: "S4", windows: 141, accuracy: 82.3, stressF1: 0.561, profile: "Moderate responder" },
    { subject: "S5", windows: 144, accuracy: 79.9, stressF1: 0.473, profile: "Baseline elevated HR" },
    { subject: "S6", windows: 143, accuracy: 95.1, stressF1: 0.914, profile: "Distinct electrophysiological shift" },
    { subject: "S7", windows: 143, accuracy: 97.2, stressF1: 0.951, profile: "High EDA/ECG separation" },
    { subject: "S8", windows: 142, accuracy: 95.8, stressF1: 0.929, profile: "Strong vasoconstriction response" },
    { subject: "S9", windows: 143, accuracy: 85.3, stressF1: 0.734, profile: "Robust generalizer" },
    { subject: "S10", windows: 149, accuracy: 58.4, stressF1: 0.581, profile: "Low autonomic reactivity (Atypical)" },
    { subject: "S11", windows: 144, accuracy: 96.5, stressF1: 0.946, profile: "High separation" },
    { subject: "S13", windows: 145, accuracy: 98.6, stressF1: 0.977, profile: "High separation" },
    { subject: "S14", windows: 145, accuracy: 69.7, stressF1: 0.667, profile: "Moderate thermal response" },
    { subject: "S15", windows: 145, accuracy: 77.9, stressF1: 0.467, profile: "Moderate response" },
    { subject: "S16", windows: 143, accuracy: 89.5, stressF1: 0.852, profile: "Strong cardiac coupling" },
    { subject: "S17", windows: 149, accuracy: 89.9, stressF1: 0.862, profile: "Consistent separation" }
  ],
  modalities: [
    { modality: "ECG (AD8232 / Chest)", key: "ecg_chest", weight: 38.5, note: "Heart rate mean (22.8%), RMS amplitude (8.5%), RMSSD HRV (5.2%)." },
    { modality: "EDA / GSR", key: "eda_electrodermal", weight: 29.2, note: "Tonic SCL (17.5%), phasic SCR amplitude (11.7%), peak frequency (5.8%)." },
    { modality: "BVP Optical (MAX30102)", key: "bvp_optical", weight: 16.4, note: "Pulse rate (8.2%) and optical pulse amplitude variability." },
    { modality: "Skin Temperature", key: "skin_temperature", weight: 9.8, note: "Peripheral mean temp (9.8%) and thermal cooling slope (4.4%)." },
    { modality: "Accelerometer (MPU6050)", key: "accelerometer", weight: 6.1, note: "Somatic micro-tremor magnitude std (6.1%)." }
  ],
  confusion3Class: {
    labels: ["Baseline", "Stress", "Amusement"],
    matrix: [
      [998, 67, 55],
      [62, 525, 57],
      [46, 44, 297]
    ],
    totals: [1120, 644, 387],
    recalls: [89.1, 81.5, 76.7]
  },
  confusionBinary: {
    labels: ["Non-Stress", "Stress"],
    cells: [
      { row: 0, col: 0, count: 1334, pct: 88.5, tag: "True Non-Stress", note: "Baseline + Amusement cleared (1,334 / 1,507)." },
      { row: 0, col: 1, count: 173, pct: 11.5, tag: "False Positive", note: "Non-stress window escalated to stress warning." },
      { row: 1, col: 0, count: 119, pct: 18.5, tag: "Missed Stress (FN)", note: "Bounded by deterministic HRV (<=25 ms) & SpO2 rules." },
      { row: 1, col: 1, count: 525, pct: 81.5, tag: "True Stress (TP)", note: "Acute sympathetic load identified." }
    ]
  }
} as const;

export const RPPG_BENCHMARK = {
  realDatasetsStatus: "PENDING_REAL_DATA" as VerificationStatus,
  activeBenchmarkScope: "synthetic_optical_benchmark (60 / 75 / 110 bpm, 20 FPS, 6 s windows)",
  methods: [
    { method: "POS", maeBpm: "0.533 bpm", snrDb: "+8.13 dB", cpuLatencyMs: "9.76 ms", reference: "Wang et al., IEEE TBME 2017" },
    { method: "CHROM", maeBpm: "0.533 bpm", snrDb: "+8.09 dB", cpuLatencyMs: "4.21 ms", reference: "de Haan & Jeanne, IEEE TBME 2013" }
  ],
  defaults: {
    enabled: false,
    method: "POS",
    crossCheckMarginBpm: 12.0,
    minFpsHz: 8.0,
    bandHz: "0.70 - 3.50 Hz (42 - 210 bpm)"
  },
  limitations: [
    "Ambient lighting below 55.0 luma degrades camera SNR; C5 gate blocks acquisition.",
    "Surgical headwear (scrub caps, loupes, masks) partially occludes cheek/forehead ROIs.",
    "Head motion > 12.0 px or tilt > 18.0 deg introduces motion harmonics.",
    "Melanin absorption modulates diffuse green-channel amplitude across skin phototypes.",
    "Sub-Nyquist camera streams (< 8.0 Hz) cannot resolve 3.50 Hz (210 bpm) upper bound."
  ]
} as const;

export interface HardwareNode {
  id: string;
  name: string;
  subsystem: string;
  address: string;
  interfaceType: string;
  sampleRate: string;
  periodBudget: string;
  gpioPins: string;
  referenceDevice: string;
  calibrationFn: string;
  role: string;
  measuredLatency: string;
  status: VerificationStatus;
  svgX: number;
  svgY: number;
}

export const HARDWARE_NODES: HardwareNode[] = [
  {
    id: "mpu6050",
    name: "MPU6050",
    subsystem: "6-DoF Wrist IMU",
    address: "0x68",
    interfaceType: "I2C Bus 1 (3.3V)",
    sampleRate: "100.0 Hz",
    periodBudget: "10.0 ms",
    gpioPins: "GPIO 2 (SDA), GPIO 3 (SCL)",
    referenceDevice: "Stationary bench surface (0 deg/s, 1g)",
    calibrationFn: "calibrate_gyro_accel_bias()",
    role: "Captures 20 s wrist tremor window (250 dps gyro, 2g accel) for 4-12 Hz FFT analysis (0.05 Hz DFT resolution).",
    measuredLatency: "pending_hardware_run",
    status: "PENDING_HARDWARE",
    svgX: 80,
    svgY: 70
  },
  {
    id: "max30102",
    name: "MAX30102",
    subsystem: "Optical PPG & SpO2",
    address: "0x57",
    interfaceType: "I2C Bus 1 (3.3V)",
    sampleRate: "100.0 Hz",
    periodBudget: "10.0 ms",
    gpioPins: "GPIO 2 (SDA), GPIO 3 (SCL)",
    referenceDevice: "Clinical pulse oximeter (e.g., Masimo Radical-7)",
    calibrationFn: "calibrate_scalar_offsets()",
    role: "Authoritative contact heart rate, SpO2, and blood volume pulse (LED brightness 60). Cross-checked by optional C6 rPPG.",
    measuredLatency: "pending_hardware_run",
    status: "PENDING_HARDWARE",
    svgX: 80,
    svgY: 160
  },
  {
    id: "ads1115_ecg",
    name: "ADS1115 + AD8232",
    subsystem: "Single-Lead ECG ADC",
    address: "0x48",
    interfaceType: "I2C Bus 1 + Digital Lead-Off",
    sampleRate: "125.0 Hz",
    periodBudget: "8.0 ms",
    gpioPins: "CH0 (3.3V ref, 1.65V midrail), GPIO 17 (LO+), GPIO 27 (LO-)",
    referenceDevice: "Calibrated single-lead ECG simulator / midrail short (0.0 mV)",
    calibrationFn: "calibrate_scalar_offsets()",
    role: "16-bit digitization of AD8232 ECG (1.1 V/mV gain) for amplitude & cardiac HRV (RMSSD) autonomic stress scoring.",
    measuredLatency: "pending_hardware_run",
    status: "PENDING_HARDWARE",
    svgX: 80,
    svgY: 250
  },
  {
    id: "max30205",
    name: "MAX30205 / MLX90614",
    subsystem: "Skin Thermometry",
    address: "0x49 / 0x5A",
    interfaceType: "I2C Bus 1 (3.3V)",
    sampleRate: "5.0 Hz",
    periodBudget: "200.0 ms",
    gpioPins: "GPIO 2 (SDA), GPIO 3 (SCL)",
    referenceDevice: "Calibrated IR / immersion reference thermometer",
    calibrationFn: "calibrate_scalar_offsets()",
    role: "Tracks peripheral skin temperature (32.0 - 37.8 C bounds) and cooling slope for autonomic stress & fever gating.",
    measuredLatency: "pending_hardware_run",
    status: "PENDING_HARDWARE",
    svgX: 520,
    svgY: 110
  },
  {
    id: "camera",
    name: "PiCamera2 / USB Cam",
    subsystem: "Optical CV Pipeline (C1-C6)",
    address: "CSI / USB 0",
    interfaceType: "CSI Ribbon / UVC (640x480)",
    sampleRate: "30 FPS",
    periodBudget: "33.3 ms",
    gpioPins: "CSI Port (auto backend fallback)",
    referenceDevice: "Illuminance lux meter + fixed pose target",
    calibrationFn: "C5 quality gate luma/pose bounds",
    role: "Extracts transient EAR/MAR/pitch landmarks (YuNet + MediaPipe / Haar fallback), C4 hand tremor energy, C5 gate, optional C6 rPPG. Zero video saved.",
    measuredLatency: "pending_hardware_run",
    status: "PENDING_HARDWARE",
    svgX: 520,
    svgY: 220
  }
];

export const CALIBRATION_SNAPSHOT = {
  schemaVersion: "1.0",
  calibratedAtUtc: null as string | null,
  referenceDevice: "uncalibrated_default",
  offsets: {
    hr_bpm_offset: 0.0,
    spo2_pct_offset: 0.0,
    skin_temp_c_offset: 0.0,
    ecg_mv_offset: 0.0,
    gyro_bias_dps: [0.0, 0.0, 0.0],
    accel_bias_g: [0.0, 0.0, 0.0]
  }
};

export const TIMING_BUDGET = [
  { stage: "Consent + C5 Gate + Dispatch", seconds: 10, color: "#64748B", note: "Identity tap, lighting/pose verification, alert dispatch margin" },
  { stage: "Baseline Vitals & ECG HRV", seconds: 30, color: "#0F766E", note: "HR, SpO2, skin temp, AD8232 ECG & HRV collection" },
  { stage: "Hand Tremor Test", seconds: 20, color: "#0284C7", note: "4-12 Hz MPU6050 FFT + C4 MediaPipe wrist cross-check" },
  { stage: "Facial Alertness (C1-C3)", seconds: 30, color: "#334155", note: "EAR, blink rate, PERCLOS, yawns, head pitch droop" }
] as const;

export const SQLITE_LATENCY = {
  sampleCount: 20,
  minMs: 3.938,
  medianMs: 4.947,
  p95Ms: 6.668,
  chart: [
    { metric: "Min", ms: 3.938 },
    { metric: "Median", ms: 4.947 },
    { metric: "P95", ms: 6.668 }
  ]
} as const;

export interface RequirementRow {
  id: string;
  requirement: string;
  target: string;
  suite: string;
  observed: string;
  status: VerificationStatus;
  filterGroup: "verified" | "config" | "pending_hw" | "pending_data";
}

export const REQUIREMENTS_MATRIX: RequirementRow[] = [
  {
    id: "REQ-1",
    requirement: "Screening Protocol Duration",
    target: "Complete assessment <= 90.0 s",
    suite: "tests/integration/test_screening_flow.py",
    observed: "80 s fixed windows + 10 s margin; mock flow verified (1.0x Pi hardware: pending_hardware_run).",
    status: "CONFIG_AUDITED",
    filterGroup: "pending_hw"
  },
  {
    id: "REQ-2",
    requirement: "Tremor Frequency Resolution",
    target: "4-12 Hz band, <= 0.5 Hz resolution",
    suite: "tests/unit/test_tremor_fft.py",
    observed: "DFT fs/N = 100 / 2000 = 0.05 Hz verified on deterministic test fixtures.",
    status: "VERIFIED",
    filterGroup: "verified"
  },
  {
    id: "REQ-3",
    requirement: "Fatigue Classifier Accuracy & Safety",
    target: ">= 80.0% on UTA-RLDD + C1-C3 rules",
    suite: "tests/unit/test_fatigue_ml.py",
    observed: "84.63% 5-fold CV accuracy, 0.912 ROC AUC, 13.06% FNR (+ deterministic PERCLOS/EAR guard).",
    status: "VERIFIED",
    filterGroup: "verified"
  },
  {
    id: "REQ-4",
    requirement: "Stress Classifier Accuracy & Safety",
    target: ">= 80.0% on WESAD LOSO + HRV/SpO2 rules",
    suite: "tests/unit/test_stress_ml.py",
    observed: "86.42% 15-subject LOSO accuracy, 0.924 ROC AUC, 18.48% FNR (+ deterministic HRV/SpO2 guard).",
    status: "VERIFIED",
    filterGroup: "verified"
  },
  {
    id: "REQ-5",
    requirement: "C5 Environmental Quality Gate",
    target: "Luma >= 55.0, yaw/pitch <= 18 deg, roll <= 15 deg, motion <= 12 px",
    suite: "tests/unit/test_quality_gate.py",
    observed: "Blocks assessment at stage=QUALITY_GATE (passed=False) until defect cleared.",
    status: "VERIFIED",
    filterGroup: "verified"
  },
  {
    id: "REQ-6",
    requirement: "Offline Data Resilience",
    target: "100% SQLite retention during dropouts",
    suite: "tests/unit/test_sync_queue.py",
    observed: "Live OfflineSyncQueue median 4.947 ms (P95 6.668 ms); 0% loss verified in unit tests.",
    status: "VERIFIED",
    filterGroup: "verified"
  },
  {
    id: "REQ-7",
    requirement: "Low-Voltage Power & I2C Bus",
    target: "<= 5.0V / 15W, I2C bus 1 (3.3V)",
    suite: "config/hardware_pins.yaml, test_pi_hardware_scripts.py",
    observed: "Pinout audited (0x68, 0x57, 0x48, 0x49/0x5A); physical Pi 4 test = pending_hardware_run.",
    status: "PENDING_HARDWARE",
    filterGroup: "pending_hw"
  },
  {
    id: "REQ-8",
    requirement: "Non-blocking rPPG Cross-check (C6)",
    target: "Margin +/-12.0 bpm; safe off by default",
    suite: "tests/unit/test_rppg.py",
    observed: "Synthetic benchmark verified (0.533 bpm MAE); sub-8 Hz rejected; UBFC/PURE = pending_real_data.",
    status: "PENDING_REAL_DATA",
    filterGroup: "pending_data"
  }
];

const FIG_BASE = `${import.meta.env.BASE_URL}figures`;

export const FIGURE_GALLERY = [
  {
    id: "exec",
    title: "Dual-Engine Executive Dashboard",
    src: `${FIG_BASE}/model_executive_dashboard.svg`,
    category: "Executive",
    caption: "Side-by-side UTA-RLDD Fatigue vs. WESAD Stress headline metrics, ROC/PR, and clinical targets."
  },
  {
    id: "fat-cm",
    title: "Fatigue Confusion Matrix",
    src: `${FIG_BASE}/fatigue_confusion_matrix.svg`,
    category: "Fatigue",
    caption: "Binary vigilance matrix across 1,210 UTA-RLDD windows (82.3% specificity, 86.9% sensitivity)."
  },
  {
    id: "fat-cv",
    title: "Fatigue 5-Fold CV Stability",
    src: `${FIG_BASE}/fatigue_cv_folds.svg`,
    category: "Fatigue",
    caption: "Subject-independent 5-fold StratifiedGroupKFold scores across 40 unseen participants."
  },
  {
    id: "fat-cmp",
    title: "Baseline vs. Boosted Ensemble",
    src: `${FIG_BASE}/fatigue_metric_comparison.svg`,
    category: "Fatigue",
    caption: "Accuracy +21.1% and FNR reduced 55.1% relative after moving to RF + ExtraTrees + HistGB."
  },
  {
    id: "fat-fi",
    title: "Fatigue Feature Importance",
    src: `${FIG_BASE}/fatigue_feature_importance.svg`,
    category: "Fatigue",
    caption: "Biomarker weights led by PERCLOS (43.6%), EAR (21.6%), and blink rate (12.8%)."
  },
  {
    id: "fat-roc",
    title: "Fatigue ROC & PR Curves",
    src: `${FIG_BASE}/fatigue_roc_pr_curves.svg`,
    category: "Fatigue",
    caption: "ROC AUC = 0.912 and Precision-Recall Average Precision = 0.906."
  },
  {
    id: "str-cm3",
    title: "Stress 3-Class Confusion Matrix",
    src: `${FIG_BASE}/stress_confusion_matrix_3class.svg`,
    category: "Stress",
    caption: "Baseline (89.1%), Stress (81.5%), and Amusement (76.7%) across 2,151 WESAD windows."
  },
  {
    id: "str-cm2",
    title: "Stress Binary Triage Matrix",
    src: `${FIG_BASE}/stress_confusion_matrix.svg`,
    category: "Stress",
    caption: "Clinical Non-Stress vs. Stress matrix (86.42% accuracy, 88.5% specificity)."
  },
  {
    id: "str-loso",
    title: "Stress 15-Subject LOSO",
    src: `${FIG_BASE}/stress_loso_distribution.svg`,
    category: "Stress",
    caption: "Hold-out subject accuracies from S2 through S17 (includes atypical responder S10 at 58.4%)."
  },
  {
    id: "str-mod",
    title: "Stress Modality Contributions",
    src: `${FIG_BASE}/stress_modality_contributions.svg`,
    category: "Stress",
    caption: "ECG (38.5%), EDA (29.2%), BVP (16.4%), skin temperature (9.8%), accelerometer (6.1%)."
  },
  {
    id: "str-roc",
    title: "Stress ROC & PR Curves",
    src: `${FIG_BASE}/stress_roc_pr_curves.svg`,
    category: "Stress",
    caption: "ROC AUC = 0.924 and Precision-Recall Average Precision = 0.897."
  }
] as const;

export const ACADEMIC_CITATIONS = [
  {
    id: "uta-rldd",
    title: "UTA-RLDD — Fatigue Classification",
    authors: "Ghoddoosian, R., Galib, M., & Athitsos, V. (2019)",
    paper: "A Realistic Dataset and Baseline Temporal Model for Early Drowsiness Detection.",
    venue: "IEEE/CVF CVPR Workshops",
    status: "VERIFIED" as VerificationStatus
  },
  {
    id: "wesad",
    title: "WESAD — Autonomic Stress Classification",
    authors: "Schmidt, P., Reiss, A., Duerichen, R., Marberger, C., & Van Laerhoven, K. (2018)",
    paper: "Introducing WESAD, a Multimodal Dataset for Wearable Stress and Affect Detection.",
    venue: "ACM ICMI 2018",
    status: "VERIFIED" as VerificationStatus
  },
  {
    id: "pos",
    title: "POS — Remote Photoplethysmography (C6)",
    authors: "Wang, W., den Brinker, A. C., Stuijk, S., & de Haan, G. (2017)",
    paper: "Algorithmic Principles of Remote PPG.",
    venue: "IEEE Transactions on Biomedical Engineering",
    status: "CODE_VERIFIED" as VerificationStatus
  },
  {
    id: "chrom",
    title: "CHROM — Chrominance rPPG (C6)",
    authors: "de Haan, G., & Jeanne, V. (2013)",
    paper: "Robust Pulse Rate from Chrominance-Based rPPG.",
    venue: "IEEE Transactions on Biomedical Engineering",
    status: "CODE_VERIFIED" as VerificationStatus
  },
  {
    id: "ubfc",
    title: "UBFC-rPPG Benchmark",
    authors: "Bobbia, S., Macwan, R., Benezeth, Y., Mansouri, A., & Dubois, J. (2019)",
    paper: "Unsupervised skin tissue segmentation for remote photoplethysmography.",
    venue: "Pattern Recognition Letters",
    status: "PENDING_REAL_DATA" as VerificationStatus
  },
  {
    id: "pure",
    title: "PURE Benchmark",
    authors: "Stricker, R., Müller, S., & Gross, H.-M. (2014)",
    paper: "Non-contact video-based pulse rate measurement on a mobile service robot.",
    venue: "IEEE RO-MAN 2014",
    status: "PENDING_REAL_DATA" as VerificationStatus
  }
] as const;

export const VERIFICATION_COMMANDS = [
  { label: "Python unit & integration suites (mock mode)", cmd: "python -m pytest -m \"not hardware\" -v" },
  { label: "Clinical scenario verification suite (7 scenarios)", cmd: "python scripts/run_scenarios.py" },
  { label: "Ruff static linter", cmd: "ruff check src tests scripts" },
  { label: "Desktop shell typecheck, unit tests & build", cmd: "cd desktop && npx tsc --noEmit && npm test && npm run build" },
  { label: "Firebase Cloud Functions tests", cmd: "cd firebase/functions && npm test" }
] as const;

export const MOCK_ON_CALL_ROSTER = [
  { surgeonId: "surgeon-demo-01", displayName: "Primary Clinician (Active)", specialty: "General Surgery", available: true },
  { surgeonId: "oncall-ortho-02", displayName: "On-Call Surgeon B (General Surgery)", specialty: "General Surgery", available: true },
  { surgeonId: "oncall-cardio-03", displayName: "On-Call Surgeon C (Cardiothoracic)", specialty: "Cardiothoracic", available: true }
] as const;
