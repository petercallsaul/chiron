// Exact deterministic TypeScript port of Chiron's clinical fusion rules:
// - src/chiron/fusion/fusion_engine.py
// - src/chiron/ml/fatigue_inference.py (clinical fallback & head-droop guard)
// - src/chiron/ml/stress_inference.py (HRV heuristic)
// - src/chiron/fusion/response_policy.py (rest cooldown & on-call replacement)
// - scripts/run_scenarios.py (7 clinical scenarios)

import { MOCK_ON_CALL_ROSTER, THRESHOLDS } from "../data/chironData";

export type SignalStatus = "OK" | "WARN" | "FAIL" | "UNCERTAIN" | "MISSING";
export type ReadinessState = "FIT" | "CAUTION" | "UNFIT";

export interface SimulationInputs {
  surgeonId: string;
  specialty: string;
  // C5 Environmental Gate
  luma: number;
  yawDeg: number;
  pitchDeg: number;
  rollDeg: number;
  motionPx: number;
  faceConfidence: number;
  // Vitals & ECG (30 s window)
  hrBpm: number;
  spo2Pct: number;
  skinTempC: number;
  ecgMv: number;
  ecgHrvMs: number;
  // Fatigue / Alertness C1-C3 (30 s window)
  ear: number;
  perclosPct: number;
  yawnCount: number;
  headPitchDeg: number;
  chinNoseRatio: number;
  // Tremor 4-12 Hz (20 s window)
  gyroBandPower: number;
  cameraBandEnergy: number;
  dominantFreqHz: number;
  // Optional C6 rPPG cross-check
  rppgEnabled: boolean;
  rppgHrBpm: number;
  // Missing / degraded sensor flags
  sensorQualityOk: boolean;
  fatigueMissing?: boolean;
  stressMissing?: boolean;
  vitalsMissing?: boolean;
  tremorMissing?: boolean;
}

export interface QualityGateResult {
  passed: boolean;
  stage: "QUALITY_GATE" | "PROCEED";
  defects: string[];
}

export interface SignalVerdict {
  signalName: "fatigue" | "stress" | "vitals" | "tremor";
  status: SignalStatus;
  score: number;
  weight: number;
  weightedContribution: number;
  reasons: string[];
}

export interface AssessmentOutput {
  readiness: ReadinessState;
  compositeScore: number;
  qualityGate: QualityGateResult;
  verdicts: SignalVerdict[];
  reasons: string[];
  retestRecommendedSec: number | null;
  restMessage: string | null;
  replacementSurgeonId: string | null;
  replacementSurgeonName: string | null;
  alertTriggered: boolean;
  hardOverrides: string[];
}

export interface ScenarioPreset {
  key: string;
  name: string;
  shortLabel: string;
  expectedLabel: string;
  description: string;
  inputs: SimulationInputs;
  recoveryLuma?: number;
}

function round4(value: number): number {
  return Math.round(value * 10000) / 10000;
}

function clamp01(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.max(0, Math.min(1, value));
}

export function evaluateQualityGate(inputs: SimulationInputs): QualityGateResult {
  const q = THRESHOLDS.qualityGate;
  const defects: string[] = [];

  if (inputs.faceConfidence < q.minFaceConfidence) {
    defects.push(
      `Face confidence ${inputs.faceConfidence.toFixed(2)} < ${q.minFaceConfidence.toFixed(2)}`
    );
  }
  if (inputs.luma < q.minLuma) {
    defects.push(`Ambient lighting too dark: luma ${inputs.luma.toFixed(1)} < ${q.minLuma.toFixed(1)}`);
  } else if (inputs.luma > q.maxLuma) {
    defects.push(`Ambient lighting overexposed: luma ${inputs.luma.toFixed(1)} > ${q.maxLuma.toFixed(1)}`);
  }
  if (Math.abs(inputs.yawDeg) > q.maxYawDeg) {
    defects.push(`Head yaw ${inputs.yawDeg.toFixed(1)} deg exceeds +/-${q.maxYawDeg.toFixed(0)} deg`);
  }
  if (Math.abs(inputs.pitchDeg) > q.maxPitchDeg) {
    defects.push(`Head pitch ${inputs.pitchDeg.toFixed(1)} deg exceeds +/-${q.maxPitchDeg.toFixed(0)} deg`);
  }
  if (Math.abs(inputs.rollDeg) > q.maxRollDeg) {
    defects.push(`Head roll ${inputs.rollDeg.toFixed(1)} deg exceeds +/-${q.maxRollDeg.toFixed(0)} deg`);
  }
  if (inputs.motionPx > q.maxMotionPx) {
    defects.push(`Camera motion ${inputs.motionPx.toFixed(1)} px > ${q.maxMotionPx.toFixed(1)} px`);
  }

  return {
    passed: defects.length === 0,
    stage: defects.length === 0 ? "PROCEED" : "QUALITY_GATE",
    defects
  };
}

export function isHeadDroop(headPitchDeg: number, chinNoseRatio: number): boolean {
  const cfg = THRESHOLDS.eyeAlertness;
  if (Math.abs(headPitchDeg) >= cfg.headDroopPitchDeg) return true;
  if (headPitchDeg >= 12.0 && chinNoseRatio < cfg.chinNoseRatioMin) return true;
  return false;
}

export function evaluateFatigueVerdict(inputs: SimulationInputs): SignalVerdict {
  const weight = THRESHOLDS.fusion.weights.fatigue;
  if (inputs.fatigueMissing) {
    return {
      signalName: "fatigue",
      status: "MISSING",
      score: 0.45,
      weight,
      weightedContribution: round4(0.45 * weight),
      reasons: ["Signal 'fatigue' MISSING (eye/head alertness metrics unavailable)"]
    };
  }

  const cfg = THRESHOLDS.eyeAlertness;
  const reasons: string[] = [];
  const droop = isHeadDroop(inputs.headPitchDeg, inputs.chinNoseRatio);

  let status: SignalStatus = "OK";
  let prob = 0.08;

  if (inputs.perclosPct >= cfg.perclosUnfitPct) {
    status = "FAIL";
    prob = 0.88;
    reasons.push(`PERCLOS eyelid closure critical (${inputs.perclosPct.toFixed(1)}% >= ${cfg.perclosUnfitPct.toFixed(0)}%)`);
  } else if (inputs.perclosPct >= cfg.perclosCautionPct) {
    status = "WARN";
    prob = 0.62;
    reasons.push(`PERCLOS elevated (${inputs.perclosPct.toFixed(1)}% >= ${cfg.perclosCautionPct.toFixed(0)}%)`);
  }

  if (inputs.yawnCount >= cfg.yawnsUnfitCount) {
    status = "FAIL";
    prob = Math.max(prob, 0.86);
    reasons.push(`Frequent yawning detected (${inputs.yawnCount} yawns >= ${cfg.yawnsUnfitCount})`);
  } else if (inputs.yawnCount >= cfg.yawnsCautionCount) {
    if (status === "OK") status = "WARN";
    prob = Math.max(prob, 0.58);
    reasons.push(`Repeated yawning detected (${inputs.yawnCount} yawns >= ${cfg.yawnsCautionCount})`);
  }

  if (droop) {
    if (status === "OK") status = "WARN";
    prob = Math.max(prob, 0.60);
    reasons.push(
      `Head droop detected (pitch=${inputs.headPitchDeg.toFixed(1)} deg, chin/nose=${inputs.chinNoseRatio.toFixed(2)})`
    );
  }

  if (inputs.ear < cfg.earClosedThreshold && status === "OK") {
    status = "WARN";
    prob = Math.max(prob, 0.54);
    reasons.push(`Low EAR (${inputs.ear.toFixed(2)} < ${cfg.earClosedThreshold.toFixed(2)})`);
  }

  if (reasons.length === 0) {
    reasons.push(`Alertness nominal (PERCLOS ${inputs.perclosPct.toFixed(1)}%, EAR ${inputs.ear.toFixed(2)}, ${inputs.yawnCount} yawns)`);
  }

  const score =
    status === "FAIL"
      ? Math.max(0.85, prob)
      : status === "WARN"
        ? Math.max(0.5, Math.min(0.74, prob))
        : Math.min(0.3, prob);

  return {
    signalName: "fatigue",
    status,
    score: round4(score),
    weight,
    weightedContribution: round4(score * weight),
    reasons
  };
}

export function evaluateStressVerdict(inputs: SimulationInputs): SignalVerdict {
  const weight = THRESHOLDS.fusion.weights.stress;
  if (inputs.stressMissing) {
    return {
      signalName: "stress",
      status: "MISSING",
      score: 0.45,
      weight,
      weightedContribution: round4(0.45 * weight),
      reasons: ["Signal 'stress' MISSING (wrist autonomic stress score unavailable)"]
    };
  }

  const cfg = THRESHOLDS.stress;
  let status: SignalStatus = "OK";
  let prob = 0.14;
  let reason = `Autonomic stress nominal (RMSSD HRV ${inputs.ecgHrvMs.toFixed(1)} ms)`;

  if (inputs.ecgHrvMs <= cfg.hrvUnfitMs) {
    status = "FAIL";
    prob = 0.85;
    reason = `Low cardiac HRV / high sympathetic stress (RMSSD ${inputs.ecgHrvMs.toFixed(1)} ms <= ${cfg.hrvUnfitMs.toFixed(0)} ms)`;
  } else if (inputs.ecgHrvMs <= cfg.hrvCautionMs) {
    status = "WARN";
    prob = 0.62;
    reason = `Reduced cardiac HRV (RMSSD ${inputs.ecgHrvMs.toFixed(1)} ms <= ${cfg.hrvCautionMs.toFixed(0)} ms)`;
  }

  const score =
    status === "FAIL"
      ? Math.max(0.85, prob)
      : status === "WARN"
        ? Math.max(0.5, Math.min(0.74, prob))
        : Math.min(0.3, prob);

  return {
    signalName: "stress",
    status,
    score: round4(score),
    weight,
    weightedContribution: round4(score * weight),
    reasons: [reason]
  };
}

export function evaluateVitalsVerdict(inputs: SimulationInputs): SignalVerdict {
  const weight = THRESHOLDS.fusion.weights.vitals;
  if (inputs.vitalsMissing) {
    return {
      signalName: "vitals",
      status: "MISSING",
      score: 0.45,
      weight,
      weightedContribution: round4(0.45 * weight),
      reasons: ["Signal 'vitals' MISSING (wrist pulse oximeter or thermistor unavailable)"]
    };
  }

  const v = THRESHOLDS.vitals;
  const failReasons: string[] = [];
  const warnReasons: string[] = [];
  const uncertainReasons: string[] = [];

  if (inputs.spo2Pct < v.spo2UnfitPct) {
    failReasons.push(`Critical hypoxemia: SpO2 ${inputs.spo2Pct.toFixed(1)}% < ${v.spo2UnfitPct.toFixed(1)}%`);
  } else if (inputs.spo2Pct < v.spo2MinPct) {
    warnReasons.push(`Borderline SpO2 ${inputs.spo2Pct.toFixed(1)}% < ${v.spo2MinPct.toFixed(1)}%`);
  }

  if (inputs.hrBpm < v.hrMinBpm) {
    failReasons.push(`Bradycardia threshold breached: HR ${inputs.hrBpm.toFixed(1)} < ${v.hrMinBpm.toFixed(1)} bpm`);
  } else if (inputs.hrBpm >= v.hrMaxBpm) {
    failReasons.push(`Critical tachycardia: HR ${inputs.hrBpm.toFixed(1)} >= ${v.hrMaxBpm.toFixed(1)} bpm`);
  } else if (inputs.hrBpm >= v.hrCautionHighBpm) {
    warnReasons.push(`Elevated heart rate ${inputs.hrBpm.toFixed(1)} >= ${v.hrCautionHighBpm.toFixed(1)} bpm`);
  }

  if (inputs.skinTempC < v.skinTempMinC) {
    failReasons.push(`Low skin temperature ${inputs.skinTempC.toFixed(2)} < ${v.skinTempMinC.toFixed(2)} C`);
  } else if (inputs.skinTempC >= v.skinTempMaxC) {
    failReasons.push(`High skin temperature ${inputs.skinTempC.toFixed(2)} >= ${v.skinTempMaxC.toFixed(2)} C`);
  } else if (inputs.skinTempC >= v.skinTempCautionHighC) {
    warnReasons.push(`Mildly elevated skin temp ${inputs.skinTempC.toFixed(2)} >= ${v.skinTempCautionHighC.toFixed(2)} C`);
  }

  if (!inputs.sensorQualityOk) {
    uncertainReasons.push("Vitals uncertain: degraded optical sensor contact quality flagged");
  }

  if (inputs.rppgEnabled) {
    const delta = Math.abs(inputs.hrBpm - inputs.rppgHrBpm);
    if (delta > THRESHOLDS.rppg.crossCheckMarginBpm) {
      uncertainReasons.push(
        `Vitals uncertain: rPPG HR (${inputs.rppgHrBpm.toFixed(1)} bpm) disagrees with wristband HR (${inputs.hrBpm.toFixed(1)} bpm, delta=${delta.toFixed(1)} > ${THRESHOLDS.rppg.crossCheckMarginBpm.toFixed(1)} bpm)`
      );
    }
  }

  if (failReasons.length > 0) {
    return {
      signalName: "vitals",
      status: "FAIL",
      score: 0.95,
      weight,
      weightedContribution: round4(0.95 * weight),
      reasons: [...failReasons, ...warnReasons, ...uncertainReasons]
    };
  }
  if (uncertainReasons.length > 0) {
    return {
      signalName: "vitals",
      status: "UNCERTAIN",
      score: 0.45,
      weight,
      weightedContribution: round4(0.45 * weight),
      reasons: [...uncertainReasons, ...warnReasons]
    };
  }
  if (warnReasons.length > 0) {
    return {
      signalName: "vitals",
      status: "WARN",
      score: 0.58,
      weight,
      weightedContribution: round4(0.58 * weight),
      reasons: warnReasons
    };
  }

  return {
    signalName: "vitals",
    status: "OK",
    score: 0.05,
    weight,
    weightedContribution: round4(0.05 * weight),
    reasons: ["Heart rate, SpO2, and skin temperature within nominal limits"]
  };
}

export function evaluateTremorVerdict(inputs: SimulationInputs): SignalVerdict {
  const weight = THRESHOLDS.fusion.weights.tremor;
  if (inputs.tremorMissing) {
    return {
      signalName: "tremor",
      status: "MISSING",
      score: 0.45,
      weight,
      weightedContribution: round4(0.45 * weight),
      reasons: ["Signal 'tremor' MISSING (20 s hand-steadiness window unavailable)"]
    };
  }

  const t = THRESHOLDS.tremor;
  const delta = Math.abs(inputs.gyroBandPower - inputs.cameraBandEnergy);

  if (delta > t.crossCheckMargin) {
    return {
      signalName: "tremor",
      status: "UNCERTAIN",
      score: 0.45,
      weight,
      weightedContribution: round4(0.45 * weight),
      reasons: [
        `Signal 'tremor' marked UNCERTAIN: gyro (${inputs.gyroBandPower.toFixed(3)}) vs camera (${inputs.cameraBandEnergy.toFixed(3)}) delta=${delta.toFixed(3)} > ${t.crossCheckMargin.toFixed(3)}; re-test requested`
      ]
    };
  }

  if (inputs.gyroBandPower >= t.gyroPowerUnfit || inputs.cameraBandEnergy >= t.cameraEnergyUnfit) {
    return {
      signalName: "tremor",
      status: "FAIL",
      score: 0.92,
      weight,
      weightedContribution: round4(0.92 * weight),
      reasons: [
        `Excessive 4-12 Hz hand tremor at ${inputs.dominantFreqHz.toFixed(1)} Hz (gyro=${inputs.gyroBandPower.toFixed(3)}, cam=${inputs.cameraBandEnergy.toFixed(3)})`
      ]
    };
  }

  if (inputs.gyroBandPower >= t.gyroPowerCaution || inputs.cameraBandEnergy >= t.cameraEnergyCaution) {
    return {
      signalName: "tremor",
      status: "WARN",
      score: 0.58,
      weight,
      weightedContribution: round4(0.58 * weight),
      reasons: [
        `Elevated 4-12 Hz micro-tremor at ${inputs.dominantFreqHz.toFixed(1)} Hz (gyro=${inputs.gyroBandPower.toFixed(3)}, cam=${inputs.cameraBandEnergy.toFixed(3)})`
      ]
    };
  }

  return {
    signalName: "tremor",
    status: "OK",
    score: 0.05,
    weight,
    weightedContribution: round4(0.05 * weight),
    reasons: [
      `Hands steady in 4-12 Hz band (gyro=${inputs.gyroBandPower.toFixed(3)}, cam=${inputs.cameraBandEnergy.toFixed(3)})`
    ]
  };
}

export function selectReplacementSurgeon(excludedId: string, specialty: string) {
  const candidates = MOCK_ON_CALL_ROSTER.filter(
    (entry) => entry.available && entry.surgeonId !== excludedId
  );
  if (candidates.length === 0) return null;
  const sameSpec = candidates.find(
    (entry) => entry.specialty.toLowerCase() === specialty.trim().toLowerCase()
  );
  return sameSpec ?? candidates[0];
}

export function fuseScreeningSignals(inputs: SimulationInputs): AssessmentOutput {
  const qualityGate = evaluateQualityGate(inputs);
  const fatigue = evaluateFatigueVerdict(inputs);
  const stress = evaluateStressVerdict(inputs);
  const vitals = evaluateVitalsVerdict(inputs);
  const tremor = evaluateTremorVerdict(inputs);
  const verdicts = [fatigue, stress, vitals, tremor];

  const f = THRESHOLDS.fusion;
  const weightedSum =
    fatigue.weight * fatigue.score +
    stress.weight * stress.score +
    vitals.weight * vitals.score +
    tremor.weight * tremor.score;
  const compositeScore = round4(clamp01(weightedSum));

  const reasons: string[] = [];
  let uncertainOrMissing = 0;

  for (const v of verdicts) {
    for (const r of v.reasons) {
      reasons.push(`[${v.signalName.toUpperCase()} - ${v.status}] ${r}`);
    }
    if (v.status === "UNCERTAIN" || v.status === "MISSING") {
      uncertainOrMissing += 1;
    }
  }

  const hardOverrides: string[] = [];
  const criticalVitalsBreach = f.hardUnfitOnCriticalVitals && vitals.status === "FAIL";
  const criticalTremorBreach = tremor.status === "FAIL";
  const criticalFatigueBreach = fatigue.status === "FAIL";

  if (criticalVitalsBreach) hardOverrides.push("Critical vitals breach (SpO2/HR/Temp)");
  if (criticalTremorBreach) hardOverrides.push("Pathological 4-12 Hz hand tremor");
  if (criticalFatigueBreach) hardOverrides.push("Critical fatigue (PERCLOS/Yawns)");

  const anyFail = verdicts.some((v) => v.status === "FAIL");
  const anyWarn = verdicts.some((v) => v.status === "WARN");

  let readiness: ReadinessState = "FIT";
  let retestRecommendedSec: number | null = null;
  let restMessage: string | null = null;
  let replacementSurgeonId: string | null = null;
  let replacementSurgeonName: string | null = null;
  let alertTriggered = false;

  if (
    compositeScore >= f.unfitScoreThreshold ||
    criticalVitalsBreach ||
    criticalTremorBreach ||
    criticalFatigueBreach
  ) {
    readiness = "UNFIT";
    alertTriggered = true;
    const replacement = selectReplacementSurgeon(inputs.surgeonId, inputs.specialty);
    if (replacement) {
      replacementSurgeonId = replacement.surgeonId;
      replacementSurgeonName = replacement.displayName;
    }
    reasons.push(
      `[FUSION] UNFIT triggered (score=${compositeScore.toFixed(3)}, critical_vitals=${criticalVitalsBreach}, tremor_fail=${criticalTremorBreach}, fatigue_fail=${criticalFatigueBreach}).`
    );
  } else if (
    compositeScore >= f.cautionScoreThreshold ||
    anyWarn ||
    anyFail ||
    uncertainOrMissing >= f.maxUncertainBeforeCaution
  ) {
    readiness = "CAUTION";
    retestRecommendedSec = THRESHOLDS.assessment.retestCooldownSec;
    restMessage = `Recommend rest before operating and timed re-test in ${retestRecommendedSec / 60} min (${retestRecommendedSec} s).`;
    if (uncertainOrMissing >= f.maxUncertainBeforeCaution) {
      reasons.push(
        `[FUSION] ${uncertainOrMissing} missing/uncertain signal(s) flagged — automatic CAUTION & re-test after ${retestRecommendedSec}s cooldown.`
      );
    }
  }

  return {
    readiness,
    compositeScore,
    qualityGate,
    verdicts,
    reasons,
    retestRecommendedSec,
    restMessage,
    replacementSurgeonId,
    replacementSurgeonName,
    alertTriggered,
    hardOverrides
  };
}

export const DEFAULT_INPUTS: SimulationInputs = {
  surgeonId: "surgeon-demo-01",
  specialty: "General Surgery",
  luma: 142.0,
  yawDeg: 3.5,
  pitchDeg: 4.0,
  rollDeg: 2.0,
  motionPx: 3.2,
  faceConfidence: 0.96,
  hrBpm: 70.0,
  spo2Pct: 98.5,
  skinTempC: 33.5,
  ecgMv: 1.05,
  ecgHrvMs: 56.0,
  ear: 0.29,
  perclosPct: 4.2,
  yawnCount: 0,
  headPitchDeg: 4.0,
  chinNoseRatio: 0.88,
  gyroBandPower: 0.02,
  cameraBandEnergy: 0.02,
  dominantFreqHz: 1.2,
  rppgEnabled: false,
  rppgHrBpm: 71.0,
  sensorQualityOk: true
};

export const SCENARIO_PRESETS: ScenarioPreset[] = [
  {
    key: "nominal_fit",
    name: "Scenario 1: Nominal Baseline",
    shortLabel: "1. Nominal Fit",
    expectedLabel: "FIT",
    description: "Healthy resting vitals, strong HRV, steady hands, clear lighting and vigilance.",
    inputs: { ...DEFAULT_INPUTS }
  },
  {
    key: "fatigue_caution",
    name: "Scenario 2: Severe Eye Fatigue & Droop",
    shortLabel: "2. Eye Fatigue",
    expectedLabel: "CAUTION",
    description: "Elevated PERCLOS (22.5%), repeated yawns (3), downward head pitch droop (19.5 deg).",
    inputs: {
      ...DEFAULT_INPUTS,
      hrBpm: 82.0,
      spo2Pct: 97.0,
      skinTempC: 33.8,
      ecgMv: 0.95,
      ecgHrvMs: 36.0,
      ear: 0.17,
      perclosPct: 22.5,
      yawnCount: 3,
      headPitchDeg: 19.5,
      chinNoseRatio: 0.66,
      gyroBandPower: 0.04,
      cameraBandEnergy: 0.04,
      dominantFreqHz: 2.0
    }
  },
  {
    key: "tremor_unfit",
    name: "Scenario 3: 6.5 Hz Pathological Wrist Tremor",
    shortLabel: "3. 6.5 Hz Tremor",
    expectedLabel: "UNFIT",
    description: "Corroborated 6.5 Hz tremor (gyro 0.28, camera 0.26) triggers UNFIT and peer dispatch.",
    inputs: {
      ...DEFAULT_INPUTS,
      hrBpm: 86.0,
      spo2Pct: 97.5,
      skinTempC: 33.7,
      ecgMv: 0.95,
      ecgHrvMs: 34.0,
      gyroBandPower: 0.28,
      cameraBandEnergy: 0.26,
      dominantFreqHz: 6.5
    }
  },
  {
    key: "vitals_unfit",
    name: "Scenario 4: Critical Hypoxemia (SpO2 89.5%) & Tachycardia",
    shortLabel: "4. Critical Vitals",
    expectedLabel: "UNFIT",
    description: "SpO2 89.5% (< 92%), HR 122 bpm (>= 115), Temp 38.1 C hard-override to UNFIT.",
    inputs: {
      ...DEFAULT_INPUTS,
      hrBpm: 122.0,
      spo2Pct: 89.5,
      skinTempC: 38.1,
      ecgMv: 0.82,
      ecgHrvMs: 18.0,
      gyroBandPower: 0.06,
      cameraBandEnergy: 0.06,
      dominantFreqHz: 5.0
    }
  },
  {
    key: "sensor_uncertain",
    name: "Scenario 5: Degraded Sensor Quality / Disagreement",
    shortLabel: "5. Uncertain Signal",
    expectedLabel: "CAUTION (UNCERTAIN)",
    description: "Optical contact lost and gyro (0.21) vs camera (0.04) disagree (> 0.12 margin).",
    inputs: {
      ...DEFAULT_INPUTS,
      hrBpm: 75.0,
      spo2Pct: 96.0,
      skinTempC: 33.4,
      ecgMv: 0.9,
      ecgHrvMs: 44.0,
      gyroBandPower: 0.21,
      cameraBandEnergy: 0.04,
      dominantFreqHz: 5.5,
      sensorQualityOk: false
    }
  },
  {
    key: "c5_quality_gate_recovery",
    name: "Scenario 6: C5 Quality Gate Defect Recovery (Low Lighting)",
    shortLabel: "6. C5 Dark Gate",
    expectedLabel: "FIT (after clear)",
    description: "Starts with luma 38.0 (< 55.0) blocking at QUALITY_GATE until lighting recovers.",
    inputs: {
      ...DEFAULT_INPUTS,
      luma: 38.0
    },
    recoveryLuma: 142.0
  },
  {
    key: "rppg_disagreement_uncertain",
    name: "Scenario 7: C6 rPPG Disagreement -> UNCERTAIN",
    shortLabel: "7. C6 rPPG Delta",
    expectedLabel: "CAUTION (UNCERTAIN)",
    description: "Optional rPPG enabled: camera HR (96 bpm) disagrees with MAX30102 (75 bpm, delta=21 > 12).",
    inputs: {
      ...DEFAULT_INPUTS,
      hrBpm: 75.0,
      rppgEnabled: true,
      rppgHrBpm: 96.0
    }
  }
];
