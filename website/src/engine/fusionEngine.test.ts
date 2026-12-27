import { describe, expect, it } from "vitest";
import {
  DEFAULT_INPUTS,
  evaluateQualityGate,
  evaluateVitalsVerdict,
  fuseScreeningSignals,
  isHeadDroop,
  SCENARIO_PRESETS
} from "./fusionEngine";

describe("Chiron deterministic fusion engine", () => {
  it("passes Scenario 1 (Nominal Baseline) as FIT with score < 0.35 and no replacement", () => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === "nominal_fit")!;
    const out = fuseScreeningSignals(preset.inputs);
    expect(out.readiness).toBe("FIT");
    expect(out.compositeScore).toBeLessThan(0.35);
    expect(out.replacementSurgeonId).toBeNull();
    expect(out.alertTriggered).toBe(false);
    expect(out.qualityGate.passed).toBe(true);
  });

  it("passes Scenario 2 (Eye Fatigue & Droop) as CAUTION with 900 s cooldown", () => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === "fatigue_caution")!;
    const out = fuseScreeningSignals(preset.inputs);
    expect(out.readiness).toBe("CAUTION");
    expect(out.retestRecommendedSec).toBe(900);
    expect(out.restMessage).toContain("15 min");
    expect(out.alertTriggered).toBe(false);
  });

  it("passes Scenario 3 (6.5 Hz Tremor) as UNFIT with same-specialty peer replacement", () => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === "tremor_unfit")!;
    const out = fuseScreeningSignals(preset.inputs);
    expect(out.readiness).toBe("UNFIT");
    expect(out.alertTriggered).toBe(true);
    expect(out.replacementSurgeonId).toBe("oncall-ortho-02");
  });

  it("passes Scenario 4 (Critical Hypoxemia & Tachycardia) as UNFIT hard override", () => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === "vitals_unfit")!;
    const out = fuseScreeningSignals(preset.inputs);
    expect(out.readiness).toBe("UNFIT");
    expect(out.hardOverrides.length).toBeGreaterThan(0);
    expect(out.reasons.some((r) => r.toLowerCase().includes("hypoxemia"))).toBe(true);
    expect(out.reasons.some((r) => r.toLowerCase().includes("tachycardia"))).toBe(true);
  });

  it("passes Scenario 5 (Sensor Disagreement) as CAUTION with UNCERTAIN signals", () => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === "sensor_uncertain")!;
    const out = fuseScreeningSignals(preset.inputs);
    expect(out.readiness).toBe("CAUTION");
    expect(out.retestRecommendedSec).toBe(900);
    expect(out.reasons.some((r) => r.toLowerCase().includes("uncertain"))).toBe(true);
  });

  it("blocks Scenario 6 at C5 QUALITY_GATE until lighting defect is cleared", () => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === "c5_quality_gate_recovery")!;
    const blocked = evaluateQualityGate(preset.inputs);
    expect(blocked.passed).toBe(false);
    expect(blocked.stage).toBe("QUALITY_GATE");

    const recovered = fuseScreeningSignals({
      ...preset.inputs,
      luma: preset.recoveryLuma ?? 142
    });
    expect(recovered.qualityGate.passed).toBe(true);
    expect(recovered.readiness).toBe("FIT");
  });

  it("flags Scenario 7 C6 rPPG disagreement > 12 bpm as UNCERTAIN -> CAUTION", () => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === "rppg_disagreement_uncertain")!;
    const out = fuseScreeningSignals(preset.inputs);
    expect(out.readiness).toBe("CAUTION");
    expect(out.reasons.some((r) => r.toLowerCase().includes("rppg"))).toBe(true);
  });

  it("enforces exact boundary rules on SpO2, HR, head droop, and missing signals", () => {
    expect(evaluateVitalsVerdict({ ...DEFAULT_INPUTS, spo2Pct: 91.9 }).status).toBe("FAIL");
    expect(evaluateVitalsVerdict({ ...DEFAULT_INPUTS, spo2Pct: 92.0 }).status).toBe("WARN");
    expect(evaluateVitalsVerdict({ ...DEFAULT_INPUTS, spo2Pct: 95.0 }).status).toBe("OK");
    expect(evaluateVitalsVerdict({ ...DEFAULT_INPUTS, hrBpm: 47.9 }).status).toBe("FAIL");
    expect(evaluateVitalsVerdict({ ...DEFAULT_INPUTS, hrBpm: 115.0 }).status).toBe("FAIL");

    // Upright clinician guard: pitch < 12 deg never flags droop regardless of chin/nose ratio
    expect(isHeadDroop(10.0, 0.55)).toBe(false);
    expect(isHeadDroop(12.0, 0.69)).toBe(true);
    expect(isHeadDroop(12.0, 0.70)).toBe(false);
    expect(isHeadDroop(18.0, 0.90)).toBe(true);

    // Missing signal degrades FIT to CAUTION
    const missingOut = fuseScreeningSignals({ ...DEFAULT_INPUTS, fatigueMissing: true });
    expect(missingOut.readiness).toBe("CAUTION");
    expect(missingOut.verdicts.find((v) => v.signalName === "fatigue")?.status).toBe("MISSING");
  });

  it("computes exact weighted sum matching 0.30/0.20/0.25/0.25", () => {
    const out = fuseScreeningSignals(DEFAULT_INPUTS);
    const manual = out.verdicts.reduce((acc, v) => acc + v.weight * v.score, 0);
    expect(out.compositeScore).toBeCloseTo(manual, 4);
  });
});
