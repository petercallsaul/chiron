import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { Play, RotateCcw, ShieldAlert, Sun } from "lucide-react";
import {
  DEFAULT_INPUTS,
  fuseScreeningSignals,
  SCENARIO_PRESETS,
  type SimulationInputs
} from "../engine/fusionEngine";
import { LiveEcgCanvas } from "../components/LiveEcgCanvas";
import { TremorSpectrumCanvas } from "../components/TremorSpectrumCanvas";
import { FacePoseReticle } from "../components/FacePoseReticle";
import { MetricControl } from "../components/MetricControl";
import { StatusTag } from "../components/StatusTag";

const STAGES = [
  { id: 0, label: "Consent", sub: "Identity" },
  { id: 1, label: "C5 Gate", sub: "Light / Pose" },
  { id: 2, label: "Vitals + ECG", sub: "30 s" },
  { id: 3, label: "Tremor FFT", sub: "20 s" },
  { id: 4, label: "Alertness", sub: "30 s C1–C3" },
  { id: 5, label: "Verdict", sub: "Fusion" }
] as const;

type ControlTab = "vitals" | "alertness" | "tremor" | "gate";

export function SimulatorPage({ onAnnounce }: { onAnnounce: (msg: string) => void }) {
  const [searchParams] = useSearchParams();
  const [activeKey, setActiveKey] = useState<string>("nominal_fit");
  const [controlTab, setControlTab] = useState<ControlTab>("vitals");
  const [inputs, setInputs] = useState<SimulationInputs>({ ...DEFAULT_INPUTS });
  const [stageIdx, setStageIdx] = useState<number>(5);
  const [isPlaying, setIsPlaying] = useState<boolean>(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    document.title = "Simulator — Chiron Pre-Op Screening";
  }, []);

  useEffect(() => {
    const requested = searchParams.get("scenario");
    if (!requested) return;
    const found = SCENARIO_PRESETS.find((s) => s.key === requested);
    if (found) {
      setActiveKey(found.key);
      setInputs({ ...found.inputs });
      setStageIdx(found.key === "c5_quality_gate_recovery" ? 1 : 5);
    }
  }, [searchParams]);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearInterval(timerRef.current);
    };
  }, []);

  const output = useMemo(() => fuseScreeningSignals(inputs), [inputs]);

  const stopPlayback = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current);
      timerRef.current = null;
    }
    setIsPlaying(false);
  };

  const applyPreset = (key: string) => {
    const preset = SCENARIO_PRESETS.find((s) => s.key === key);
    if (!preset) return;
    stopPlayback();
    setActiveKey(preset.key);
    setInputs({ ...preset.inputs });
    setStageIdx(preset.key === "c5_quality_gate_recovery" ? 1 : 5);
    if (key === "fatigue_caution") setControlTab("alertness");
    else if (key === "tremor_unfit" || key === "sensor_uncertain") setControlTab("tremor");
    else if (key === "c5_quality_gate_recovery" || key === "rppg_disagreement_uncertain") setControlTab("gate");
    else setControlTab("vitals");
    onAnnounce(`Loaded ${preset.name}.`);
  };

  const playProtocol = () => {
    stopPlayback();
    setIsPlaying(true);
    setStageIdx(0);
    onAnnounce("Running accelerated 6-stage screening protocol.");
    let current = 0;
    timerRef.current = window.setInterval(() => {
      current += 1;
      if (current === 2 && !fuseScreeningSignals(inputs).qualityGate.passed) {
        setStageIdx(1);
        stopPlayback();
        onAnnounce("Blocked at C5 quality gate until defect is cleared.");
        return;
      }
      if (current >= 5) {
        setStageIdx(5);
        stopPlayback();
        onAnnounce(`Protocol complete. Readiness: ${fuseScreeningSignals(inputs).readiness}.`);
        return;
      }
      setStageIdx(current);
    }, 520);
  };

  const updateField = <K extends keyof SimulationInputs>(key: K, value: SimulationInputs[K]) => {
    setActiveKey("custom");
    setInputs((prev) => ({ ...prev, [key]: value }));
  };

  const clearLightingDefect = () => {
    setInputs((prev) => ({ ...prev, luma: 142.0 }));
    setStageIdx(5);
    onAnnounce("Ambient lighting restored to 142 luma. C5 gate cleared.");
  };

  const ecgTone =
    inputs.spo2Pct < 92 || inputs.hrBpm >= 115 || inputs.hrBpm < 48 || inputs.ecgHrvMs <= 25
      ? "fail"
      : inputs.spo2Pct < 95 || inputs.hrBpm >= 100 || inputs.ecgHrvMs <= 42
        ? "warn"
        : "ok";

  const bannerClass =
    !output.qualityGate.passed
      ? "is-unfit"
      : output.readiness === "FIT"
        ? "is-fit"
        : output.readiness === "CAUTION"
          ? "is-caution"
          : "is-unfit";

  return (
    <div className="subpage-wrap">
      <div className="section-header" style={{ marginBottom: 24 }}>
        <div>
          <p className="kicker">Live Deterministic Console</p>
          <h1 className="section-title">
            6-Stage Screening <em>Simulator.</em>
          </h1>
          <p className="section-desc">
            Real-time TypeScript port of <code>fusion_engine.py</code> and{" "}
            <code>chiron_thresholds.yaml</code>. Every waveform reacts live to the active scenario
            or manual override.
          </p>
        </div>
        <div style={{ display: "flex", gap: 10, flexWrap: "wrap" }}>
          <button type="button" className="btn-primary" onClick={playProtocol} disabled={isPlaying}>
            <Play size={14} strokeWidth={2} aria-hidden="true" />
            {isPlaying ? "Running..." : "Play 6-Stage Flow"}
          </button>
          <button type="button" className="btn-secondary" onClick={() => applyPreset("nominal_fit")}>
            <RotateCcw size={14} strokeWidth={1.75} aria-hidden="true" />
            Reset
          </button>
        </div>
      </div>

      {/* 7 Real Scenarios */}
      <div className="preset-strip" role="group" aria-label="Clinical test scenarios">
        {SCENARIO_PRESETS.map((preset) => (
          <button
            key={preset.key}
            type="button"
            className={`preset-btn${activeKey === preset.key ? " is-active" : ""}`}
            aria-pressed={activeKey === preset.key}
            onClick={() => applyPreset(preset.key)}
          >
            {preset.shortLabel}
          </button>
        ))}
      </div>

      {/* Hardware Stage Rail */}
      <div className="stage-rail" aria-label="Protocol stages">
        {STAGES.map((stage) => {
          const isBlocked = stage.id === 1 && !output.qualityGate.passed;
          const isActive = stage.id === stageIdx;
          const isDone = stage.id < stageIdx && !isBlocked;
          return (
            <div
              key={stage.id}
              className={`stage-node${isBlocked ? " is-blocked" : isActive ? " is-active" : isDone ? " is-done" : ""}`}
            >
              <strong>{stage.label}</strong>
              <span className="mono">{isBlocked ? "BLOCKED" : stage.sub}</span>
            </div>
          );
        })}
      </div>

      {/* 3-Channel Live Instrument Scopes */}
      <div className="scopes-grid">
        <LiveEcgCanvas
          hrBpm={inputs.hrBpm}
          hrvMs={inputs.ecgHrvMs}
          spo2Pct={inputs.spo2Pct}
          tone={ecgTone}
        />
        <TremorSpectrumCanvas
          gyroBandPower={inputs.gyroBandPower}
          cameraBandEnergy={inputs.cameraBandEnergy}
          dominantFreqHz={inputs.dominantFreqHz}
        />
        <FacePoseReticle
          perclosPct={inputs.perclosPct}
          ear={inputs.ear}
          yawnCount={inputs.yawnCount}
          headPitchDeg={inputs.headPitchDeg}
          chinNoseRatio={inputs.chinNoseRatio}
          luma={inputs.luma}
          motionPx={inputs.motionPx}
          qualityPassed={output.qualityGate.passed}
        />
      </div>

      {/* Console Grid: Tabbed Controls Left | Verdict + Breakdown Right */}
      <div className="sim-grid">
        <section className="instrument-panel" aria-label="Signal parameter controls">
          <div className="tab-strip" style={{ width: "100%", justifyContent: "space-between", marginBottom: 14 }} role="tablist" aria-label="Control category">
            {[
              { id: "vitals", label: "Vitals" },
              { id: "alertness", label: "Alertness" },
              { id: "tremor", label: "Tremor" },
              { id: "gate", label: "Gate & rPPG" }
            ].map((t) => (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={controlTab === t.id}
                className={`tab-btn${controlTab === t.id ? " is-active" : ""}`}
                style={{ flex: 1, padding: "6px 10px" }}
                onClick={() => setControlTab(t.id as ControlTab)}
              >
                {t.label}
              </button>
            ))}
          </div>

          {controlTab === "vitals" && (
            <div>
              <MetricControl
                label="Heart Rate (MAX30102)"
                value={inputs.hrBpm}
                min={38}
                max={140}
                step={1}
                unit="bpm"
                hint="Nominal 48–99 · Caution >= 100 · UNFIT >= 115 or < 48"
                onChange={(v) => updateField("hrBpm", v)}
              />
              <MetricControl
                label="SpO2"
                value={inputs.spo2Pct}
                min={84}
                max={100}
                step={0.5}
                unit="%"
                hint="Nominal >= 95.0 · Caution < 95.0 · UNFIT < 92.0"
                onChange={(v) => updateField("spo2Pct", v)}
              />
              <MetricControl
                label="Skin Temperature"
                value={inputs.skinTempC}
                min={30.5}
                max={39.5}
                step={0.1}
                unit="C"
                hint="Nominal 32.0–37.3 · Caution >= 37.4 · UNFIT >= 37.8"
                onChange={(v) => updateField("skinTempC", v)}
              />
              <MetricControl
                label="ECG HRV (RMSSD)"
                value={inputs.ecgHrvMs}
                min={10}
                max={90}
                step={1}
                unit="ms"
                hint="Nominal > 42 · Caution <= 42 · UNFIT <= 25"
                onChange={(v) => updateField("ecgHrvMs", v)}
              />
            </div>
          )}

          {controlTab === "alertness" && (
            <div>
              <MetricControl
                label="PERCLOS Eyelid Closure"
                value={inputs.perclosPct}
                min={0}
                max={50}
                step={0.5}
                unit="%"
                hint="Caution >= 15.0% · UNFIT >= 30.0%"
                onChange={(v) => updateField("perclosPct", v)}
              />
              <MetricControl
                label="Eye Aspect Ratio (EAR)"
                value={inputs.ear}
                min={0.1}
                max={0.38}
                step={0.01}
                unit="r"
                hint="Closed cutoff: 0.19"
                onChange={(v) => updateField("ear", v)}
              />
              <MetricControl
                label="Yawn Count"
                value={inputs.yawnCount}
                min={0}
                max={6}
                step={1}
                unit="cnt"
                hint="Caution >= 2 · UNFIT >= 4"
                onChange={(v) => updateField("yawnCount", v)}
              />
              <MetricControl
                label="Head Pitch Angle"
                value={inputs.headPitchDeg}
                min={0}
                max={30}
                step={0.5}
                unit="deg"
                hint="Droop >= 18 deg (or >= 12 deg with chin/nose < 0.70)"
                onChange={(v) => updateField("headPitchDeg", v)}
              />
              <MetricControl
                label="Chin / Nose Ratio"
                value={inputs.chinNoseRatio}
                min={0.5}
                max={1.0}
                step={0.01}
                unit="r"
                hint="Foreshortening cutoff 0.70 (ignored if pitch < 12 deg)"
                onChange={(v) => updateField("chinNoseRatio", v)}
              />
            </div>
          )}

          {controlTab === "tremor" && (
            <div>
              <MetricControl
                label="MPU6050 Gyro Band Power"
                value={inputs.gyroBandPower}
                min={0}
                max={0.4}
                step={0.01}
                unit="pwr"
                hint="Caution >= 0.08 · UNFIT >= 0.20"
                onChange={(v) => updateField("gyroBandPower", v)}
              />
              <MetricControl
                label="C4 Camera Hand Energy"
                value={inputs.cameraBandEnergy}
                min={0}
                max={0.4}
                step={0.01}
                unit="eng"
                hint="Cross-check margin: |gyro - cam| <= 0.12"
                onChange={(v) => updateField("cameraBandEnergy", v)}
              />
              <MetricControl
                label="Dominant Peak Frequency"
                value={inputs.dominantFreqHz}
                min={1}
                max={14}
                step={0.5}
                unit="Hz"
                hint="Surgical tremor evaluation band: 4.0–12.0 Hz"
                onChange={(v) => updateField("dominantFreqHz", v)}
              />
            </div>
          )}

          {controlTab === "gate" && (
            <div>
              <MetricControl
                label="Ambient Luminance"
                value={inputs.luma}
                min={15}
                max={255}
                step={1}
                unit="luma"
                hint="Pass bounds: 55.0–240.0 luma"
                onChange={(v) => updateField("luma", v)}
              />
              <MetricControl
                label="Camera Motion"
                value={inputs.motionPx}
                min={0}
                max={25}
                step={0.5}
                unit="px"
                hint="Max allowed: 12.0 px"
                onChange={(v) => updateField("motionPx", v)}
              />
              <div style={{ paddingTop: 14, display: "flex", flexDirection: "column", gap: 10 }}>
                <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13, cursor: "pointer", color: "var(--fg-secondary)" }}>
                  <input
                    type="checkbox"
                    checked={inputs.sensorQualityOk}
                    onChange={(e) => updateField("sensorQualityOk", e.target.checked)}
                  />
                  Optical contact sensor quality OK (MAX30102)
                </label>
                <label style={{ display: "flex", alignItems: "center", gap: 10, fontSize: 13, cursor: "pointer", color: "var(--fg-secondary)" }}>
                  <input
                    type="checkbox"
                    checked={inputs.rppgEnabled}
                    onChange={(e) => updateField("rppgEnabled", e.target.checked)}
                  />
                  Enable optional C6 rPPG cross-check (off by default)
                </label>
              </div>
              {inputs.rppgEnabled && (
                <MetricControl
                  label="C6 rPPG Optical HR"
                  value={inputs.rppgHrBpm}
                  min={42}
                  max={160}
                  step={1}
                  unit="bpm"
                  hint="Disagreement > 12.0 bpm flags UNCERTAIN"
                  onChange={(v) => updateField("rppgHrBpm", v)}
                />
              )}
            </div>
          )}
        </section>

        <section style={{ display: "flex", flexDirection: "column", gap: 18 }} aria-label="Fusion verdict">
          <div className={`verdict-card ${bannerClass}`}>
            <div>
              <p className="kicker" style={{ marginBottom: 6 }}>
                {!output.qualityGate.passed ? "Stage Blocked · C5 Quality Gate" : "Composite Readiness Verdict"}
              </p>
              <div className="verdict-state">
                {!output.qualityGate.passed ? "QUALITY_GATE" : output.readiness}
              </div>
              <p style={{ fontSize: 14, marginTop: 10, color: "var(--fg-secondary)", maxWidth: "52ch" }}>
                {!output.qualityGate.passed
                  ? "Screening paused until lighting, pose, and motion defects clear."
                  : output.readiness === "FIT"
                    ? "All physiological and optical thresholds nominal. Cleared for scrub."
                    : output.readiness === "CAUTION"
                      ? output.restMessage
                      : `Supervisor alert queued. Non-punitive replacement: ${output.replacementSurgeonName ?? "None available"}.`}
              </p>
            </div>
            <div style={{ textAlign: "right" }}>
              <p className="kicker" style={{ marginBottom: 4 }}>Composite Score</p>
              <p className="mono" style={{ fontSize: 36, fontWeight: 600, color: "#FFFFFF", lineHeight: 1 }}>
                {output.compositeScore.toFixed(3)}
              </p>
              <p className="metric-control-hint" style={{ marginTop: 6 }}>
                CAUTION &gt;= 0.35 · UNFIT &gt;= 0.65
              </p>
            </div>
          </div>

          {!output.qualityGate.passed && (
            <div className="notice-line" style={{ borderLeftColor: "var(--fail)", justifyContent: "space-between", alignItems: "center", flexWrap: "wrap" }}>
              <span style={{ color: "var(--fail)" }}>
                <strong>C5 Defects:</strong> {output.qualityGate.defects.join(" · ")}
              </span>
              <button type="button" className="btn-primary btn-sm" onClick={clearLightingDefect}>
                <Sun size={14} aria-hidden="true" />
                Restore Lighting (142 luma)
              </button>
            </div>
          )}

          {output.hardOverrides.length > 0 && output.qualityGate.passed && (
            <div className="notice-line" style={{ borderLeftColor: "var(--fail)", alignItems: "center" }}>
              <ShieldAlert size={16} style={{ color: "var(--fail)", flexShrink: 0 }} aria-hidden="true" />
              <span style={{ color: "var(--fail)" }}>
                <strong>Deterministic Hard Override:</strong> {output.hardOverrides.join(" · ")}
              </span>
            </div>
          )}

          <div className="instrument-flush">
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Signal</th>
                    <th>Status</th>
                    <th>Score</th>
                    <th>Weight</th>
                    <th>Contribution</th>
                    <th>Rationale</th>
                  </tr>
                </thead>
                <tbody>
                  {output.verdicts.map((v) => (
                    <tr key={v.signalName}>
                      <td><strong style={{ textTransform: "capitalize" }}>{v.signalName}</strong></td>
                      <td><StatusTag status={v.status} /></td>
                      <td className="mono">{v.score.toFixed(2)}</td>
                      <td className="mono">{v.weight.toFixed(2)}</td>
                      <td className="mono">{v.weightedContribution.toFixed(4)}</td>
                      <td style={{ fontSize: 12.5 }}>{v.reasons.join(" ")}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="formula-bar" style={{ marginTop: 0 }}>
            score ={" "}
            {output.verdicts
              .map((v) => `${v.weight.toFixed(2)}*${v.score.toFixed(2)} (${v.signalName})`)
              .join(" + ")}{" "}
            = <strong>{output.compositeScore.toFixed(4)}</strong>
          </div>
        </section>
      </div>
    </div>
  );
}
