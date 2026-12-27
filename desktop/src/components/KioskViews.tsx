import { useEffect } from "react";
import {
  IconActivity,
  IconCheckup,
  IconClose,
  IconEye,
  IconHand,
  IconHeartRate,
  IconLungs,
  IconMedicalKit,
  IconMedicalShield,
  IconMicroscope,
  IconStethoscope,
  IconThermometer,
} from "./Icons";
import { ProgressRing, Sparkline } from "./StatusShell";
import type {
  AssessmentResult,
  AssessmentStage,
  SurgeonProfile,
  TelemetryFrame,
} from "../types/chiron";

const PROTOCOL_STEPS: { key: AssessmentStage; label: string; meta: string }[] = [
  { key: "IDLE", label: "Check-In", meta: "Surgeon ID" },
  { key: "CONSENT", label: "Consent", meta: "Biometrics" },
  { key: "QUALITY_GATE", label: "C5 Gate", meta: "Pose & Luma" },
  { key: "BASELINE", label: "Baseline", meta: "30s ANS" },
  { key: "TREMOR", label: "Tremor", meta: "20s IMU/Hand" },
  { key: "ALERTNESS", label: "Alertness", meta: "30s Eye/rPPG" },
];

const STAGE_ORDER: AssessmentStage[] = [
  "IDLE",
  "CONSENT",
  "QUALITY_GATE",
  "BASELINE",
  "TREMOR",
  "ALERTNESS",
  "RESULT",
];

function CheckGlyph() {
  return (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <polyline points="20 6 9 17 4 12" />
    </svg>
  );
}

function PlayGlyph() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
      <polygon points="6 4 20 12 6 20 6 4" />
    </svg>
  );
}

function clampPct(value: number, min: number, max: number): number {
  if (max <= min) return 0;
  return Math.max(4, Math.min(100, Math.round(((value - min) / (max - min)) * 100)));
}

export function ScreeningStepper({
  stage,
  onSelectStep1,
}: {
  stage: AssessmentStage;
  onSelectStep1?: () => void;
}) {
  const activeIdx = STAGE_ORDER.indexOf(stage);
  const effectiveIdx = activeIdx === -1 ? 0 : activeIdx;

  return (
    <nav className="stepper-rail figma-card panel-surface" aria-label="Pre-operative screening stages">
      <ol className="stepper-list">
        {PROTOCOL_STEPS.map((step, idx) => {
          const isComplete = stage === "RESULT" || effectiveIdx > idx;
          const isCurrent = stage !== "RESULT" && effectiveIdx === idx;
          const cls = isComplete
            ? "step-node is-done"
            : isCurrent
              ? "step-node is-active"
              : "step-node";
          const canOpenStep1 = step.key === "IDLE" && effectiveIdx === 0 && Boolean(onSelectStep1);

          return (
            <li key={step.key} className={cls}>
              {idx > 0 && (
                <span
                  className={`step-connector ${effectiveIdx >= idx || stage === "RESULT" ? "is-lit" : ""}`}
                  aria-hidden="true"
                />
              )}
              {canOpenStep1 ? (
                <button
                  type="button"
                  className="step-node-btn"
                  onClick={onSelectStep1}
                  title="Open Step 1 Check-In Window"
                >
                  <div className="step-badge" aria-hidden="true">
                    {isComplete ? <CheckGlyph /> : idx + 1}
                  </div>
                  <div className="step-copy">
                    <span className="step-title">{step.label}</span>
                    <span className="step-meta">{step.meta}</span>
                  </div>
                </button>
              ) : (
                <>
                  <div className="step-badge" aria-hidden="true">
                    {isComplete ? <CheckGlyph /> : idx + 1}
                  </div>
                  <div className="step-copy">
                    <span className="step-title">{step.label}</span>
                    <span className="step-meta">{step.meta}</span>
                  </div>
                </>
              )}
            </li>
          );
        })}
      </ol>
      <div className={`stepper-status-tag ${stage === "RESULT" ? "is-complete" : ""}`}>
        {stage === "RESULT" ? "Protocol Complete" : `Stage ${Math.min(effectiveIdx + 1, 6)} / 6`}
      </div>
    </nav>
  );
}

export function KioskCheckInStrip({
  surgeons,
  selectedSurgeonId,
  onSelectSurgeon,
  onOpenCheckInModal,
  onStartScreening,
  checkInModalOpen,
  busy,
}: {
  surgeons: SurgeonProfile[];
  selectedSurgeonId: string;
  onSelectSurgeon: (id: string) => void;
  onOpenCheckInModal: () => void;
  onStartScreening: () => void;
  checkInModalOpen: boolean;
  busy: boolean;
}) {
  const selectedSurgeon =
    surgeons.find((s) => s.surgeon_id === selectedSurgeonId) ?? null;

  return (
    <section className="figma-card checkin-strip" aria-label="Quick Pre-Op Check-In Bar">
      <div className="checkin-strip-surgeon">
        <span className="checkin-step-pill">Step 1</span>
        {checkInModalOpen ? (
          <strong className="checkin-strip-name">
            {selectedSurgeon ? selectedSurgeon.display_name : "Select Operating Surgeon"}
          </strong>
        ) : (
          <select
            id="surgeon-select"
            aria-label="Operating Surgeon"
            className="checkin-strip-select"
            value={selectedSurgeonId}
            onChange={(e) => onSelectSurgeon(e.target.value)}
            disabled={busy || surgeons.length === 0}
          >
            {surgeons.length === 0 ? (
              <option value="">No surgeons loaded</option>
            ) : (
              surgeons.map((s) => (
                <option key={s.surgeon_id} value={s.surgeon_id}>
                  {s.display_name} — {s.specialty}
                </option>
              ))
            )}
          </select>
        )}
      </div>

      <div className="checkin-strip-actions">
        <button
          type="button"
          className="btn-secondary btn-sm"
          disabled={busy}
          onClick={onOpenCheckInModal}
        >
          <IconStethoscope width={14} height={14} />
          <span>Check-In / Surgeon...</span>
        </button>
        <button
          id="start-screening-btn"
          type="button"
          className="btn-primary btn-sm"
          disabled={busy || !selectedSurgeon}
          onClick={onStartScreening}
        >
          <PlayGlyph />
          <span>{busy ? "Initializing..." : "Start Pre-Op Screening"}</span>
        </button>
      </div>
    </section>
  );
}

export function KioskCheckInModal({
  surgeons,
  selectedSurgeonId,
  onSelectSurgeon,
  onStartScreening,
  onClose,
  busy,
  cameraMode,
  sensorMode,
  cameraReady,
}: {
  surgeons: SurgeonProfile[];
  selectedSurgeonId: string;
  onSelectSurgeon: (id: string) => void;
  onStartScreening: () => void;
  onClose: () => void;
  busy: boolean;
  cameraMode: string;
  sensorMode: string;
  cameraReady: boolean;
}) {
  const selectedSurgeon =
    surgeons.find((s) => s.surgeon_id === selectedSurgeonId) ?? null;

  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <section
        className="modal-card modal-panel kiosk-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="checkin-modal-title"
        onKeyDown={(e) => {
          if (e.key === "Escape") onClose();
        }}
      >
        <div className="modal-header card-dashed-head">
          <div className="hero-title-row">
            <div className="hero-icon-pill" aria-hidden="true">
              <IconStethoscope width={22} height={22} />
            </div>
            <div>
              <span className="stage-eyebrow">Step 1 · Pre-Op Identity &amp; Readiness</span>
              <h2 id="checkin-modal-title">Pre-Op Surgeon Check-In</h2>
              <p className="panel-subtitle">
                Multimodal AD8232 cardiac HRV, hand tremor, and ocular fatigue clearance before scrubbing in.
              </p>
            </div>
          </div>
          <div className="kiosk-modal-head-right">
            <span className={`badge ${cameraReady ? "badge-ok" : "badge-warn"}`}>
              {cameraMode === "mock" ? "Simulator Feed" : cameraReady ? "Webcam Ready" : "Camera Check"}
            </span>
            <button
              type="button"
              className="btn-ghost btn-sm"
              aria-label="Close Check-In Window"
              onClick={onClose}
            >
              <IconClose width={16} height={16} />
            </button>
          </div>
        </div>

        <div className="protocol-chip-strip three-up" aria-label="Protocol timing summary">
          <span className="proto-chip">
            <div className="proto-chip-head">
              <IconCheckup width={15} height={15} />
              <strong>60s Dual-Modal Screening</strong>
            </div>
            <span>ANS baseline, tremor &amp; ocular check</span>
          </span>
          <span className="proto-chip">
            <div className="proto-chip-head">
              <IconEye width={15} height={15} />
              <strong>Optical CV + Vital Gate</strong>
            </div>
            <span>C5 alignment, PERCLOS &amp; rPPG pulse</span>
          </span>
          <span className="proto-chip">
            <div className="proto-chip-head">
              <IconMedicalShield width={15} height={15} />
              <strong>Offline-Safe Ledger</strong>
            </div>
            <span>Encrypted SQLite + Firestore sync</span>
          </span>
        </div>

        <div className="checkin-form">
          <label className="field-block" htmlFor="surgeon-select">
            <span>Operating Surgeon</span>
            <select
              id="surgeon-select"
              value={selectedSurgeonId}
              onChange={(e) => onSelectSurgeon(e.target.value)}
              disabled={busy || surgeons.length === 0}
            >
              {surgeons.length === 0 ? (
                <option value="">No surgeons loaded in catalog</option>
              ) : (
                surgeons.map((s) => (
                  <option key={s.surgeon_id} value={s.surgeon_id}>
                    {s.display_name} — {s.specialty} ({s.surgeon_id})
                  </option>
                ))
              )}
            </select>
          </label>

          {!selectedSurgeon ? (
            <div className="inline-err" role="status">
              Select a valid registered surgeon from the operating roster before starting screening.
            </div>
          ) : (
            <div className="surgeon-summary-card">
              <div>
                <span className="meta-label">Assigned Clinician</span>
                <strong>{selectedSurgeon.display_name}</strong>
              </div>
              <div>
                <span className="meta-label">Specialty</span>
                <span className="badge badge-indigo cap">{selectedSurgeon.specialty}</span>
              </div>
              <div>
                <span className="meta-label">Input Pipeline</span>
                <strong>
                  {cameraMode === "mock" ? "Simulated Cam" : "Live Webcam"} +{" "}
                  {sensorMode === "hardware" ? "AD8232 ECG + I2C" : "WESAD ECG Mock"}
                </strong>
              </div>
            </div>
          )}
        </div>

        <div className="stage-actions">
          <button
            type="button"
            className="btn-primary btn-lg"
            disabled={busy || !selectedSurgeon}
            onClick={onStartScreening}
          >
            <PlayGlyph />
            <span>{busy ? "Initializing Session..." : "Start Pre-Op Screening"}</span>
          </button>
          <button type="button" className="btn-secondary" onClick={onClose}>
            Done
          </button>
        </div>
      </section>
    </div>
  );
}

export function KioskConsentView({
  surgeon,
  busy,
  onConsent,
  onAbort,
}: {
  surgeon: SurgeonProfile | null;
  busy: boolean;
  onConsent: () => void;
  onAbort: () => void;
}) {
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key === "Escape" && !busy) onAbort();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onAbort]);

  return (
    <div
      className="modal-backdrop"
      role="presentation"
      onClick={(e) => {
        if (e.target === e.currentTarget && !busy) onAbort();
      }}
    >
      <section
        className="modal-card modal-panel kiosk-modal"
        role="dialog"
        aria-modal="true"
        aria-labelledby="consent-modal-title"
        onKeyDown={(e) => {
          if (e.key === "Escape" && !busy) onAbort();
        }}
      >
        <div className="modal-header card-dashed-head">
          <div className="hero-title-row">
            <div className="stage-icon-pill" aria-hidden="true">
              <IconMedicalShield width={20} height={20} />
            </div>
            <div>
              <span className="stage-eyebrow">Step 2 · Informed Biometric Authorization</span>
              <h2 id="consent-modal-title">Sensor &amp; Optical Capture Consent</h2>
              <p className="panel-subtitle">
                Confirm pre-operative biometric acquisition for{" "}
                <strong>{surgeon?.display_name ?? "Selected Surgeon"}</strong>.
              </p>
            </div>
          </div>
          <span className="badge badge-indigo">HIPAA-Aligned Local Audit</span>
        </div>

        <div className="consent-box">
          <p>
            During the screening protocol, Chiron analyzes non-diagnostic readiness signals to detect acute fatigue,
            motor tremor, and autonomic stress:
          </p>
          <ul className="consent-points">
            <li>
              <strong>Optical Facial Metrics (RAM-only):</strong> Eye Aspect Ratio (EAR), PERCLOS blink closure,
              head pose, and non-contact rPPG pulse derived in memory without saving raw video frames.
            </li>
            <li>
              <strong>Cardiac &amp; Tremor Telemetry:</strong> Heart rate, SpO2, skin temperature, AD8232 Single-Lead ECG &amp; HRV,
              3-axis gyroscope spectra, and hand landmark jitter.
            </li>
            <li>
              <strong>Readiness Classification:</strong> Outputs FIT, CAUTION (15-min cooldown), or UNFIT
              (automatic on-call coverage suggestion).
            </li>
          </ul>
        </div>

        <div className="stage-actions">
          <button type="button" className="btn-primary btn-lg" disabled={busy} onClick={onConsent}>
            {busy ? "Recording Consent..." : "I Consent — Begin C5 Gate"}
          </button>
          <button type="button" className="btn-ghost" disabled={busy} onClick={onAbort}>
            Cancel
          </button>
        </div>
      </section>
    </div>
  );
}

export function QualityGateView({
  telemetry,
  stageElapsedSec,
  stageDurationSec,
  busy,
  onAbort,
}: {
  telemetry: TelemetryFrame | null;
  stageElapsedSec: number;
  stageDurationSec: number;
  busy: boolean;
  onAbort: () => void;
}) {
  const qg = telemetry?.quality_gate;
  const maxDur = stageDurationSec > 0 ? stageDurationSec : 20;
  const lumaOk = qg ? qg.luma >= 55 && qg.luma <= 240 : false;
  const poseOk = qg
    ? Math.abs(qg.yaw_deg) <= 18 && Math.abs(qg.pitch_deg) <= 18 && Math.abs(qg.roll_deg) <= 15
    : false;
  const motionOk = qg ? qg.motion_px <= 12 : false;

  return (
    <section className="panel figma-card stage-panel" aria-label="C5 Quality Gate">
      <div className="stage-header card-dashed-head">
        <div className="hero-title-row">
          <div className="stage-icon-pill" aria-hidden="true">
            <IconEye width={20} height={20} />
          </div>
          <div>
            <span className="stage-eyebrow">Step 3 · C5 Optical Calibration</span>
            <h2>Camera Alignment &amp; Exposure Gate</h2>
            <p className="panel-subtitle">
              Center face inside the optical guide ring under balanced illumination to begin capture.
            </p>
          </div>
        </div>
        <span className={`badge ${qg?.passed ? "badge-ok" : "badge-warn"}`}>
          {qg?.passed ? "C5 Gate Locked" : "Aligning..."}
        </span>
      </div>

      <div className="stage-ring-row">
        <ProgressRing
          value={stageElapsedSec}
          max={maxDur}
          label={`${Math.round(stageElapsedSec)}s`}
          sublabel={`/ ${Math.round(maxDur)}s gate`}
          tone={qg?.passed ? "emerald" : "amber"}
        />

        <div className="c5-checklist">
          <div className={`c5-item ${qg?.face_detected ? "is-pass" : "is-fail"}`}>
            <span>Face Lock</span>
            <strong>{qg?.face_detected ? "Detected" : "Searching"}</strong>
          </div>
          <div className={`c5-item ${lumaOk ? "is-pass" : "is-warn"}`}>
            <span>Illumination</span>
            <strong>{qg ? `${Math.round(qg.luma)} luma` : "--"}</strong>
          </div>
          <div className={`c5-item ${poseOk ? "is-pass" : "is-warn"}`}>
            <span>Head Alignment</span>
            <strong>
              {qg ? `${qg.yaw_deg.toFixed(0)}° / ${qg.pitch_deg.toFixed(0)}°` : "--"}
            </strong>
          </div>
          <div className={`c5-item ${motionOk ? "is-pass" : "is-warn"}`}>
            <span>Motion Stability</span>
            <strong>{qg ? `${qg.motion_px.toFixed(1)} px` : "--"}</strong>
          </div>
        </div>
      </div>

      {qg?.guidance_messages && qg.guidance_messages.length > 0 && (
        <div className="guidance-strip" role="status">
          {qg.guidance_messages.map((msg) => (
            <span key={msg} className="guidance-pill">
              {msg}
            </span>
          ))}
        </div>
      )}

      <div className="stage-actions">
        <button type="button" className="btn-ghost" disabled={busy} onClick={onAbort}>
          Abort Screening
        </button>
      </div>
    </section>
  );
}

function DualTimerHeader({
  stageTitle,
  instruction,
  stageElapsedSec,
  stageDurationSec,
  totalElapsedSec,
  totalDurationSec,
  tone = "indigo",
}: {
  stageTitle: string;
  instruction: string;
  stageElapsedSec: number;
  stageDurationSec: number;
  totalElapsedSec: number;
  totalDurationSec: number;
  tone?: "indigo" | "emerald" | "amber";
}) {
  const sMax = Math.max(1, stageDurationSec);
  const tMax = Math.max(1, totalDurationSec);
  const sRem = Math.max(0, Math.ceil(sMax - stageElapsedSec));
  const stagePct = Math.max(0, Math.min(100, (stageElapsedSec / sMax) * 100));
  const overallPct = Math.max(0, Math.min(100, (totalElapsedSec / tMax) * 100));

  return (
    <div className="dual-timer-wrap">
      <div className="dual-timers-grid">
        <div className="timer-card">
          <div className="timer-card-top">
            <span className="timer-label">{stageTitle} Timer</span>
            <strong className="timer-countdown mono">{sRem}s</strong>
          </div>
          <div className="figma-progress-track" aria-hidden="true">
            <div
              className={`figma-progress-fill fill-${tone}`}
              style={{ width: `${stagePct.toFixed(1)}%` }}
            />
          </div>
          <span className="timer-caption mono">
            Stage {Math.min(Math.round(stageElapsedSec), Math.round(sMax))} / {Math.round(sMax)}s
          </span>
        </div>

        <div className="timer-card">
          <div className="timer-card-top">
            <span className="timer-label">Overall Protocol</span>
            <strong className="timer-countdown mono">{Math.round(overallPct)}%</strong>
          </div>
          <div className="figma-progress-track" aria-hidden="true">
            <div
              className="figma-progress-fill fill-emerald"
              style={{ width: `${overallPct.toFixed(1)}%` }}
            />
          </div>
          <span className="timer-caption mono">
            Total {Math.min(Math.round(totalElapsedSec), Math.round(tMax))} / {Math.round(tMax)}s
          </span>
        </div>
      </div>
      <p className="timer-instruction">{instruction}</p>
    </div>
  );
}

export function BaselineVitalsView({
  telemetry,
  stageElapsedSec,
  stageDurationSec,
  totalElapsedSec,
  totalDurationSec,
  busy,
  onAbort,
}: {
  telemetry: TelemetryFrame | null;
  stageElapsedSec: number;
  stageDurationSec: number;
  totalElapsedSec: number;
  totalDurationSec: number;
  busy: boolean;
  onAbort: () => void;
}) {
  const v = telemetry?.vitals;
  const dur = Math.round(stageDurationSec > 0 ? stageDurationSec : 30);
  return (
    <section className="panel figma-card stage-panel" aria-label="Autonomic Baseline Stage">
      <div className="stage-header card-dashed-head">
        <div className="hero-title-row">
          <div className="stage-icon-pill" aria-hidden="true">
            <IconHeartRate width={20} height={20} />
          </div>
          <div>
            <span className="stage-eyebrow">Step 4 · Resting Autonomic Calibration</span>
            <h2>ANS Baseline Capture</h2>
            <p className="panel-subtitle">
              Establishing resting HRV, AD8232 ECG stability, and skin temperature baselines.
            </p>
          </div>
        </div>
        <span className="badge badge-indigo">Sampling {dur}s</span>
      </div>

      <DualTimerHeader
        stageTitle="Baseline"
        instruction="Breathe evenly and keep shoulders relaxed while wristband and optical sensors lock baseline."
        stageElapsedSec={stageElapsedSec}
        stageDurationSec={stageDurationSec || 30}
        totalElapsedSec={totalElapsedSec}
        totalDurationSec={totalDurationSec || 80}
        tone="indigo"
      />

      <div className="stage-focus-banner">
        <div className="focus-metric">
          <span>Autonomic Stability</span>
          <strong className="mono">
            {v
              ? `${v.hr_bpm?.toFixed(1) ?? "--"} bpm · ${v.ecg_hrv_ms?.toFixed(1) ?? "--"} ms HRV`
              : "Calibrating..."}
          </strong>
        </div>
        <div className="focus-metric">
          <span>Optical Reference</span>
          <strong>{telemetry?.quality_gate?.face_detected ? "Face Tracked (rPPG Ready)" : "Keep Face Centered"}</strong>
        </div>
        <div className="focus-metric">
          <span>IMU Rest Stability</span>
          <strong className="mono">
            {telemetry?.gyro_dps
              ? `${Math.hypot(...telemetry.gyro_dps).toFixed(1)} °/s (Resting)`
              : "Calibrating..."}
          </strong>
        </div>
      </div>

      <div className="stage-actions">
        <button type="button" className="btn-ghost" disabled={busy} onClick={onAbort}>
          Abort Screening
        </button>
      </div>
    </section>
  );
}

export function TremorTestView({
  telemetry,
  stageElapsedSec,
  stageDurationSec,
  totalElapsedSec,
  totalDurationSec,
  busy,
  onAbort,
}: {
  telemetry: TelemetryFrame | null;
  stageElapsedSec: number;
  stageDurationSec: number;
  totalElapsedSec: number;
  totalDurationSec: number;
  busy: boolean;
  onAbort: () => void;
}) {
  const [gx, gy, gz] = telemetry?.gyro_dps ?? [0, 0, 0];
  const mag = Math.hypot(gx, gy, gz);
  const pct = Math.min(100, (mag / 10) * 100);
  const handStatus =
    telemetry?.hand_detected === true
      ? "Hand Tracked (MediaPipe)"
      : telemetry?.hand_detected === false
        ? "Raise Dominant Hand in Frame"
        : "Scanning Optical Hand...";

  return (
    <section className="panel figma-card stage-panel" aria-label="Postural Tremor Stage">
      <div className="stage-header card-dashed-head">
        <div className="hero-title-row">
          <div className="stage-icon-pill is-amber" aria-hidden="true">
            <IconHand width={20} height={20} />
          </div>
          <div>
            <span className="stage-eyebrow">Step 5 · Motor Tremor FFT (4–12 Hz)</span>
            <h2>Postural Hand &amp; Wrist Tremor Test</h2>
            <p className="panel-subtitle">
              Spectral IMU gyroscope + optical fingertip jitter analysis.
            </p>
          </div>
        </div>
        <span className={`badge ${telemetry?.hand_detected ? "badge-ok" : "badge-warn"}`}>
          {handStatus}
        </span>
      </div>

      <DualTimerHeader
        stageTitle="Tremor"
        instruction="Hold your dominant hand steady at chest height in view of the camera."
        stageElapsedSec={stageElapsedSec}
        stageDurationSec={stageDurationSec || 20}
        totalElapsedSec={totalElapsedSec}
        totalDurationSec={totalDurationSec || 80}
        tone="amber"
      />

      <div className="tremor-panel">
        <div className="tremor-head">
          <span>Gyro Triaxial Vector Magnitude</span>
          <strong className="mono">{telemetry?.gyro_dps ? mag.toFixed(2) : "--"} °/s</strong>
        </div>
        <div className="figma-progress-track" aria-hidden="true">
          <div
            className={`figma-progress-fill ${mag > 4.5 ? "fill-rose" : mag > 2.4 ? "fill-amber" : "fill-emerald"}`}
            style={{ width: `${pct.toFixed(1)}%` }}
          />
        </div>
        <div className="axes-row mono">
          <span>X {gx.toFixed(2)}°/s</span>
          <span>Y {gy.toFixed(2)}°/s</span>
          <span>Z {gz.toFixed(2)}°/s</span>
        </div>
      </div>

      <div className="stage-actions">
        <button type="button" className="btn-ghost" disabled={busy} onClick={onAbort}>
          Abort Screening
        </button>
      </div>
    </section>
  );
}

export function AlertnessCheckView({
  telemetry,
  stageElapsedSec,
  stageDurationSec,
  totalElapsedSec,
  totalDurationSec,
  busy,
  onAbort,
}: {
  telemetry: TelemetryFrame | null;
  stageElapsedSec: number;
  stageDurationSec: number;
  totalElapsedSec: number;
  totalDurationSec: number;
  busy: boolean;
  onAbort: () => void;
}) {
  const isMock = telemetry?.camera_mode === "mock";
  const earStr = telemetry?.ear != null ? telemetry.ear.toFixed(3) : isMock ? "0.310" : "--";
  const marStr = telemetry?.mar != null ? telemetry.mar.toFixed(3) : isMock ? "0.140" : "--";
  const perclosStr =
    telemetry?.perclos_pct != null ? `${telemetry.perclos_pct.toFixed(1)}%` : isMock ? "3.2%" : "--";
  const pitchVal = telemetry?.head_pitch_deg ?? telemetry?.quality_gate?.pitch_deg;
  const pitchStr = pitchVal != null ? `${pitchVal.toFixed(1)}°` : "--";
  const rppgStr =
    telemetry?.rppg_hr_bpm != null ? `${telemetry.rppg_hr_bpm.toFixed(0)} bpm` : "Collecting...";

  return (
    <section className="panel figma-card stage-panel" aria-label="Ocular Alertness & rPPG Stage">
      <div className="stage-header card-dashed-head">
        <div className="hero-title-row">
          <div className="stage-icon-pill" aria-hidden="true">
            <IconEye width={20} height={20} />
          </div>
          <div>
            <span className="stage-eyebrow">Step 6 · Ocular Fatigue &amp; Non-Contact Pulse</span>
            <h2>Alertness, Blink &amp; rPPG Capture</h2>
            <p className="panel-subtitle">
              Real-time EAR, MAR, PERCLOS blink ratio, and optical pulse fusion.
            </p>
          </div>
        </div>
        <span className="badge badge-indigo">Sampling 30s</span>
      </div>

      <DualTimerHeader
        stageTitle="Alertness"
        instruction="Look naturally toward the optical lens and blink normally while ocular alertness scores fuse."
        stageElapsedSec={stageElapsedSec}
        stageDurationSec={stageDurationSec || 30}
        totalElapsedSec={totalElapsedSec}
        totalDurationSec={totalDurationSec || 80}
        tone="indigo"
      />

      <div className="cv-metrics-grid">
        <div className="cv-tile">
          <span>EAR</span>
          <strong className="mono">{earStr}</strong>
        </div>
        <div className="cv-tile">
          <span>MAR</span>
          <strong className="mono">{marStr}</strong>
        </div>
        <div className="cv-tile">
          <span>PERCLOS</span>
          <strong className="mono">{perclosStr}</strong>
        </div>
        <div className="cv-tile">
          <span>Pitch / rPPG</span>
          <strong className="mono">
            {pitchStr} · {rppgStr}
          </strong>
        </div>
      </div>

      <div className="stage-actions">
        <button type="button" className="btn-ghost" disabled={busy} onClick={onAbort}>
          Abort Screening
        </button>
      </div>
    </section>
  );
}

function formatCooldown(sec: number): string {
  const mins = Math.floor(sec / 60);
  const rem = Math.max(0, sec % 60);
  return `${String(mins).padStart(2, "0")}:${String(rem).padStart(2, "0")}`;
}

export function ScreeningResultView({
  result,
  surgeon,
  onReset,
  busy,
}: {
  result: AssessmentResult;
  surgeon: SurgeonProfile | null;
  onReset: () => void;
  busy: boolean;
}) {
  const tone =
    result.readiness === "FIT"
      ? "fit"
      : result.readiness === "CAUTION"
        ? "caution"
        : "unfit";
  const riskPct = Math.max(0, Math.min(100, Math.round(result.composite_score * 100)));

  return (
    <section className={`panel figma-card result-panel result-${tone}`} aria-label="Pre-Op Readiness Verdict">
      <div className={`result-banner banner-${tone}`}>
        <div>
          <span className="stage-eyebrow">
            Clinical Decision · {surgeon?.display_name ?? result.surgeon_id}
          </span>
          <h2>RESULT: {result.readiness}</h2>
          <p className="panel-subtitle">
            Session <code>{result.session_id}</code> · Composite Risk Score{" "}
            <strong className="mono">{riskPct}%</strong>
          </p>
        </div>

        <div className="result-header-actions">
          <span className={`readiness-pill pill-${tone}`}>{result.readiness}</span>
          <button type="button" className="btn-primary" disabled={busy} onClick={onReset}>
            Start New Screening
          </button>
        </div>
      </div>

      <div className="result-risk-bar">
        <div className="result-risk-meta">
          <span>Composite Risk Index</span>
          <strong className="mono">{riskPct}%</strong>
        </div>
        <div className="figma-progress-track" aria-hidden="true">
          <div
            className={`figma-progress-fill ${tone === "fit" ? "fill-emerald" : tone === "caution" ? "fill-amber" : "fill-rose"}`}
            style={{ width: `${Math.max(6, riskPct)}%` }}
          />
        </div>
      </div>

      {(result.retest_recommended_sec != null ||
        result.replacement_surgeon_name ||
        result.replacement_surgeon_id) && (
        <div className="result-callout-row">
          {result.retest_recommended_sec != null && (
            <div className="callout-card tone-warn">
              <span>Recommended Cooldown Before Retest</span>
              <strong className="mono">{formatCooldown(result.retest_recommended_sec)}</strong>
            </div>
          )}
          {(result.replacement_surgeon_name || result.replacement_surgeon_id) && (
            <div className="callout-card tone-err">
              <span>Escalated Replacement Coverage</span>
              <strong>{result.replacement_surgeon_name ?? result.replacement_surgeon_id}</strong>
            </div>
          )}
        </div>
      )}

      <div className="verdicts-grid">
        {result.verdicts.map((v) => {
          const vTone = v.status === "OK" ? "ok" : v.status === "WARN" ? "warn" : "err";
          const mlActive =
            Number(v.metrics?.ml_used ?? v.metrics?.ml_enabled ?? 0) > 0;
          const mlTag = mlActive ? "ML Model" : "Clinical Rules";

          return (
            <article key={v.signal_name} className={`verdict-card is-${vTone}`}>
              <div className="verdict-top">
                <strong className="cap">{v.signal_name}</strong>
                <div className="verdict-badges">
                  <span className="badge badge-idle">{mlTag}</span>
                  <span className={`badge badge-${vTone}`}>{v.status}</span>
                </div>
              </div>
              <div className="verdict-score mono">{(v.score * 100).toFixed(0)}% index</div>
              {v.reasons.length > 0 && (
                <ul className="verdict-reasons">
                  {v.reasons.map((r) => (
                    <li key={r}>{r}</li>
                  ))}
                </ul>
              )}
            </article>
          );
        })}
      </div>

      {result.reasons.length > 0 && (
        <div className="reasons-box">
          <h3>Clinical Rationale &amp; Escalation Triggers</h3>
          <ul>
            {result.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      )}
    </section>
  );
}

export function LiveBiometricSidebar({
  telemetry,
  history,
  cameraMode,
  stage,
  fatigueModelLoaded = false,
  stressModelLoaded = false,
}: {
  telemetry: TelemetryFrame | null;
  history: { hr: number[]; spo2: number[]; temp: number[]; ecg: number[]; gyro?: number[] };
  cameraMode: string;
  stage?: AssessmentStage;
  fatigueModelLoaded?: boolean;
  stressModelLoaded?: boolean;
}) {
  const v = telemetry?.vitals;
  const isMock = cameraMode === "mock";
  const [gx, gy, gz] = telemetry?.gyro_dps ?? [0, 0, 0];
  const gyroMag = Math.hypot(gx, gy, gz);
  const gyroBarPct = clampPct(gyroMag, 0, 15);

  const earTxt = telemetry?.ear != null ? telemetry.ear.toFixed(3) : "--";
  const perclosTxt =
    telemetry?.perclos_pct != null ? `${telemetry.perclos_pct.toFixed(1)}%` : "--";
  const pitchRaw = telemetry?.head_pitch_deg ?? telemetry?.quality_gate?.pitch_deg;
  const pitchTxt =
    pitchRaw != null && (telemetry?.quality_gate?.face_detected || telemetry?.head_pitch_deg != null)
      ? `${pitchRaw.toFixed(1)}°`
      : "--";
  const rppgTxt =
    telemetry?.rppg_hr_bpm != null ? `${telemetry.rppg_hr_bpm.toFixed(0)} bpm` : "--";
  const handTxt =
    telemetry?.hand_detected === true
      ? "Tracked"
      : telemetry?.hand_detected === false
        ? "Not Visible"
        : "--";

  const hrBarPct = v?.hr_bpm != null ? clampPct(v.hr_bpm, 45, 140) : 0;
  const spo2BarPct = v?.spo2_pct != null ? clampPct(v.spo2_pct, 90, 100) : 0;
  const tempBarPct = v?.skin_temp_c != null ? clampPct(v.skin_temp_c, 33, 38) : 0;
  const hrvMs = v?.ecg_hrv_ms ?? null;
  const ecgBarPct = hrvMs !== null ? clampPct(hrvMs, 15, 85) : 0;

  return (
    <aside className="telemetry-column" aria-label="Live Biometric Telemetry">
      <div className="spark-grid">
        <article className="spark-card figma-card">
          <div className="spark-header-row">
            <span className="spark-title">Heart Rate</span>
            <span className="spark-icon-pill tone-indigo" aria-hidden="true">
              <IconHeartRate width={15} height={15} />
            </span>
          </div>
          <div className="spark-value-row">
            <strong className="spark-kpi-num mono tone-teal nowrap">
              {v?.hr_bpm?.toFixed(1) ?? "--"}
              <small>{v?.hr_bpm != null ? " bpm" : ""}</small>
            </strong>
            <div className="spark-mini-chart">
              <Sparkline values={history.hr} min={45} max={140} color="#3E36B0" height={34} />
            </div>
          </div>
          <div className="figma-progress-track" aria-hidden="true">
            <div className="figma-progress-fill fill-indigo" style={{ width: `${hrBarPct}%` }} />
          </div>
        </article>

        <article className="spark-card figma-card">
          <div className="spark-header-row">
            <span className="spark-title">SpO2</span>
            <span className="spark-icon-pill tone-teal" aria-hidden="true">
              <IconLungs width={15} height={15} />
            </span>
          </div>
          <div className="spark-value-row">
            <strong className="spark-kpi-num mono tone-teal nowrap">
              {v?.spo2_pct != null ? `${v.spo2_pct.toFixed(1)}%` : "--"}
            </strong>
            <div className="spark-mini-chart">
              <Sparkline values={history.spo2} min={90} max={100} color="#128983" height={34} />
            </div>
          </div>
          <div className="figma-progress-track" aria-hidden="true">
            <div className="figma-progress-fill fill-emerald" style={{ width: `${spo2BarPct}%` }} />
          </div>
        </article>

        <article className="spark-card figma-card">
          <div className="spark-header-row">
            <span className="spark-title">Skin Temp</span>
            <span className="spark-icon-pill tone-amber" aria-hidden="true">
              <IconThermometer width={15} height={15} />
            </span>
          </div>
          <div className="spark-value-row">
            <strong className="spark-kpi-num mono nowrap">
              {v?.skin_temp_c?.toFixed(1) ?? "--"}
              <small>{v?.skin_temp_c != null ? " °C" : ""}</small>
            </strong>
            <div className="spark-mini-chart">
              <Sparkline values={history.temp} min={33} max={38} color="#D97706" height={34} />
            </div>
          </div>
          <div className="figma-progress-track" aria-hidden="true">
            <div className="figma-progress-fill fill-amber" style={{ width: `${tempBarPct}%` }} />
          </div>
        </article>

        <article className="spark-card figma-card">
          <div className="spark-header-row">
            <span className="spark-title">ECG · AD8232</span>
            <span className="spark-icon-pill tone-pink" aria-hidden="true">
              <IconActivity width={15} height={15} />
            </span>
          </div>
          <div className="spark-value-row">
            <div>
              <strong className="spark-kpi-num mono nowrap">
                {hrvMs !== null ? hrvMs.toFixed(1) : "--"}
                <small>{hrvMs !== null ? " ms" : ""}</small>
              </strong>
              <div className="spark-sub-mv mono">
                {v?.ecg_mv != null ? `${v.ecg_mv >= 0 ? "+" : ""}${v.ecg_mv.toFixed(2)} mV` : "-- mV"}
              </div>
            </div>
            <div className="spark-mini-chart">
              <Sparkline values={history.ecg} min={-1.5} max={1.5} color="#F62088" height={34} />
            </div>
          </div>
          <div className="figma-progress-track" aria-hidden="true">
            <div className="figma-progress-fill fill-rose" style={{ width: `${ecgBarPct}%` }} />
          </div>
        </article>

        <article className="spark-card figma-card span-2">
          <div className="spark-header-row">
            <span className="spark-title">IMU · Gyroscope (MPU6050/6500)</span>
            <span className="spark-icon-pill tone-cyan" aria-hidden="true">
              <IconActivity width={15} height={15} />
            </span>
          </div>
          <div className="spark-value-row">
            <div>
              <strong className="spark-kpi-num mono nowrap">
                {telemetry?.gyro_dps ? gyroMag.toFixed(1) : "--"}
                <small>{telemetry?.gyro_dps ? " °/s" : ""}</small>
              </strong>
              <div className="spark-sub-mv mono">
                {telemetry
                  ? `X: ${gx >= 0 ? "+" : ""}${gx.toFixed(1)} · Y: ${gy >= 0 ? "+" : ""}${gy.toFixed(1)} · Z: ${gz >= 0 ? "+" : ""}${gz.toFixed(1)}`
                  : "-- °/s"}
              </div>
            </div>
            <div className="spark-mini-chart">
              <Sparkline values={history.gyro ?? []} min={0} max={15} color="#0284C7" height={34} />
            </div>
          </div>
          <div className="figma-progress-track" aria-hidden="true">
            <div
              className={`figma-progress-fill ${gyroMag > 10.0 ? "fill-rose" : gyroMag > 4.0 ? "fill-amber" : "fill-cyan"}`}
              style={{ width: `${gyroBarPct}%` }}
            />
          </div>
        </article>
      </div>

      <section className="panel figma-card cv-sidebar-card" aria-label="Optical CV and Inference Engines">
        <div className="panel-header compact-header card-dashed-head">
          <div className="panel-title-row">
            <span className="stage-icon-pill is-sm" aria-hidden="true">
              <IconMicroscope width={16} height={16} />
            </span>
            <div>
              <h2>Optical CV &amp; Inference</h2>
              <p className="panel-subtitle">
                {isMock ? "WESAD-profile synthetic stream" : "MediaPipe + rPPG live stream"}
              </p>
            </div>
          </div>
          <span className="badge badge-indigo">{stage ?? telemetry?.stage ?? "IDLE"}</span>
        </div>

        <div className="cv-detail-list">
          <div className="cv-detail-row">
            <span>EAR (Eye Aspect Ratio)</span>
            <strong className="mono">{earTxt}</strong>
          </div>
          <div className="cv-detail-row">
            <span>PERCLOS (Blink Closure)</span>
            <strong className="mono">{perclosTxt}</strong>
          </div>
          <div className="cv-detail-row">
            <span>Head Pitch</span>
            <strong className="mono">{pitchTxt}</strong>
          </div>
          <div className="cv-detail-row">
            <span>Hand Tremor</span>
            <strong className={telemetry?.hand_detected ? "txt-ok" : ""}>{handTxt}</strong>
          </div>
          <div className="cv-detail-row">
            <span>rPPG HR</span>
            <strong className="mono">{rppgTxt}</strong>
          </div>
        </div>

        <div className="model-badges-box" aria-label="Inference model status">
          <div className="model-row">
            <span className="model-label">
              <IconMedicalKit width={14} height={14} />
              <span>Fatigue Engine</span>
            </span>
            <span className={`badge ${fatigueModelLoaded ? "badge-ok" : "badge-idle"}`}>
              {fatigueModelLoaded ? "Trained ML (.joblib)" : "Heuristic Baseline"}
            </span>
          </div>
          <div className="model-row">
            <span className="model-label">
              <IconMedicalKit width={14} height={14} />
              <span>Stress Engine</span>
            </span>
            <span className={`badge ${stressModelLoaded ? "badge-ok" : "badge-idle"}`}>
              {stressModelLoaded ? "Trained ML (.joblib)" : "Heuristic Baseline"}
            </span>
          </div>
        </div>
      </section>
    </aside>
  );
}
