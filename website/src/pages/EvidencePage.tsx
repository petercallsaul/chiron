import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowRight, Check, Copy } from "lucide-react";
import {
  ACADEMIC_CITATIONS,
  REQUIREMENTS_MATRIX,
  VERIFICATION_COMMANDS
} from "../data/chironData";
import { SCENARIO_PRESETS } from "../engine/fusionEngine";
import { StatusTag } from "../components/StatusTag";

type ReqFilter = "all" | "verified" | "pending_hw" | "pending_data";

function CopyCommand({ label, cmd }: { label: string; cmd: string }) {
  const [state, setState] = useState<"idle" | "copied" | "err">("idle");
  const timerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    };
  }, []);

  const handleCopy = async () => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current);
    try {
      await navigator.clipboard.writeText(cmd);
      if (mountedRef.current) setState("copied");
    } catch {
      if (mountedRef.current) setState("err");
    }
    timerRef.current = window.setTimeout(() => {
      if (mountedRef.current) setState("idle");
    }, 2000);
  };

  return (
    <div style={{ display: "flex", flexDirection: "column", gap: 6 }}>
      <span style={{ fontSize: 12.5, color: "var(--fg-secondary)" }}>{label}</span>
      <div className="code-line">
        <code>{cmd}</code>
        <button type="button" className="copy-btn" onClick={handleCopy} aria-live="polite">
          {state === "copied" ? <Check size={13} aria-hidden="true" /> : <Copy size={13} aria-hidden="true" />}
          <span>{state === "copied" ? "Copied" : state === "err" ? "Failed" : "Copy"}</span>
        </button>
      </div>
    </div>
  );
}

export function EvidencePage() {
  const [filter, setFilter] = useState<ReqFilter>("all");

  useEffect(() => {
    document.title = "Evidence Matrix — Chiron Pre-Op Screening";
  }, []);

  const filtered = REQUIREMENTS_MATRIX.filter((row) =>
    filter === "all" ? true : row.filterGroup === filter
  );

  return (
    <div className="subpage-wrap">
      <div className="section-header" style={{ marginBottom: 28 }}>
        <div>
          <p className="kicker">Auditable Verification · REQ-1 through REQ-8</p>
          <h1 className="section-title">
            Requirements &amp; <em>Evidence.</em>
          </h1>
          <p className="section-desc">
            Every requirement maps directly to its YAML target, automated suite, and honest state —
            clearly distinguishing passed benchmarks from <code>pending_hardware_run</code> and{" "}
            <code>pending_real_data</code>.
          </p>
        </div>

        <div className="tab-strip" role="group" aria-label="Filter requirements">
          {[
            { id: "all", label: "All (8)" },
            { id: "verified", label: "Verified (5)" },
            { id: "pending_hw", label: "Pending Pi 4 (2)" },
            { id: "pending_data", label: "Pending Data (1)" }
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              className={`tab-btn${filter === item.id ? " is-active" : ""}`}
              aria-pressed={filter === item.id}
              onClick={() => setFilter(item.id as ReqFilter)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      <div className="instrument-flush" style={{ marginBottom: 48 }}>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>ID</th>
                <th>Requirement</th>
                <th>Spec Target</th>
                <th>Verification Suite</th>
                <th>Observed Status</th>
                <th>Audit</th>
              </tr>
            </thead>
            <tbody>
              {filtered.map((row) => (
                <tr key={row.id}>
                  <td className="mono nowrap"><strong>{row.id}</strong></td>
                  <td><strong>{row.requirement}</strong></td>
                  <td style={{ fontSize: 12.5 }}>{row.target}</td>
                  <td><code style={{ fontSize: 11.5 }}>{row.suite}</code></td>
                  <td style={{ fontSize: 12.5 }}>{row.observed}</td>
                  <td><StatusTag status={row.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="section-header" style={{ marginBottom: 16 }}>
        <div>
          <p className="kicker">Deterministic Input / Output</p>
          <h2 style={{ fontSize: 24 }}>Clinical Scenario Suite (<code>run_scenarios.py</code>)</h2>
        </div>
        <StatusTag status="VERIFIED" customLabel="ALL 7 PASSED" />
      </div>

      <div className="instrument-flush" style={{ marginBottom: 48 }}>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Scenario</th>
                <th>Expected</th>
                <th>Key Trigger</th>
                <th>Run</th>
              </tr>
            </thead>
            <tbody>
              {SCENARIO_PRESETS.map((s) => (
                <tr key={s.key}>
                  <td><strong>{s.name}</strong></td>
                  <td className="mono nowrap">{s.expectedLabel}</td>
                  <td style={{ fontSize: 12.5 }}>{s.description}</td>
                  <td>
                    <Link
                      to={`/simulator?scenario=${s.key}`}
                      style={{ color: "var(--accent)", fontFamily: "var(--font-mono)", fontSize: 12, display: "inline-flex", alignItems: "center", gap: 4, whiteSpace: "nowrap" }}
                    >
                      Load <ArrowRight size={13} aria-hidden="true" />
                    </Link>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="section-header" style={{ marginBottom: 16 }}>
        <div>
          <p className="kicker">Academic Literature</p>
          <h2 style={{ fontSize: 24 }}>Peer-Reviewed Dataset Citations</h2>
        </div>
      </div>

      <div className="instrument-flush" style={{ marginBottom: 48 }}>
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Dataset / Method</th>
                <th>Citation</th>
                <th>Venue</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {ACADEMIC_CITATIONS.map((c) => (
                <tr key={c.id}>
                  <td><strong>{c.title}</strong></td>
                  <td style={{ fontSize: 12.5 }}>{c.authors}. <em>{c.paper}</em></td>
                  <td style={{ fontSize: 12.5 }}>{c.venue}</td>
                  <td><StatusTag status={c.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="section-header" style={{ marginBottom: 16 }}>
        <div>
          <p className="kicker">Reproducibility</p>
          <h2 style={{ fontSize: 24 }}>Verification Commands</h2>
        </div>
      </div>
      <div className="instrument-panel" style={{ display: "flex", flexDirection: "column", gap: 16 }}>
        {VERIFICATION_COMMANDS.map((item) => (
          <CopyCommand key={item.cmd} label={item.label} cmd={item.cmd} />
        ))}
      </div>
    </div>
  );
}
