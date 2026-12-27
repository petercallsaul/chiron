import type { VerificationStatus } from "../data/chironData";
import type { ReadinessState, SignalStatus } from "../engine/fusionEngine";

type AnyStatus = VerificationStatus | ReadinessState | SignalStatus;

const META: Record<AnyStatus, { label: string; tone: "ok" | "warn" | "fail" | "neutral" }> = {
  VERIFIED: { label: "Verified", tone: "ok" },
  CODE_VERIFIED: { label: "Code Verified", tone: "ok" },
  CONFIG_AUDITED: { label: "Config Audited", tone: "neutral" },
  PENDING_HARDWARE: { label: "Pending Pi 4", tone: "warn" },
  PENDING_REAL_DATA: { label: "Pending Real Data", tone: "warn" },
  FIT: { label: "FIT", tone: "ok" },
  OK: { label: "OK", tone: "ok" },
  CAUTION: { label: "CAUTION", tone: "warn" },
  WARN: { label: "WARN", tone: "warn" },
  UNCERTAIN: { label: "UNCERTAIN", tone: "warn" },
  MISSING: { label: "MISSING", tone: "warn" },
  UNFIT: { label: "UNFIT", tone: "fail" },
  FAIL: { label: "FAIL", tone: "fail" }
};

export function StatusTag({ status, customLabel }: { status: AnyStatus; customLabel?: string }) {
  const info = META[status];
  return (
    <span className={`status-tag tone-${info.tone}`}>
      {customLabel ?? info.label}
    </span>
  );
}
