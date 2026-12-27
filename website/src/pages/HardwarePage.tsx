import { useEffect, useState } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";
import {
  CALIBRATION_SNAPSHOT,
  HARDWARE_NODES,
  SQLITE_LATENCY,
  TIMING_BUDGET
} from "../data/chironData";
import { StatusTag } from "../components/StatusTag";
import { HardwarePcb3D } from "../components/HardwarePcb3D";

const DARK_TOOLTIP = {
  backgroundColor: "#0B0F14",
  border: "1px solid rgba(255,255,255,0.16)",
  borderRadius: 8,
  color: "#F4F6F8",
  fontSize: 12,
  fontFamily: "JetBrains Mono, monospace"
};

export function HardwarePage() {
  const [selectedId, setSelectedId] = useState<string>(HARDWARE_NODES[0].id);

  useEffect(() => {
    document.title = "Hardware — Chiron Pre-Op Screening";
  }, []);

  const selected = HARDWARE_NODES.find((n) => n.id === selectedId) ?? HARDWARE_NODES[0];

  return (
    <div className="subpage-wrap">
      {/* Studio Macro PCB Hero Banner */}
      <div className="hw-hero-banner" style={{ background: "#000000" }}>
        <img
          src={`${import.meta.env.BASE_URL}media/hardware-pcb.jpg`}
          alt="Custom matte-black sensor PCB macro photograph"
          className="hw-hero-img"
        />
        <div className="hw-hero-scrim" aria-hidden="true" />
        <div className="hw-hero-copy">
          <p className="kicker">Raspberry Pi 4 Model B · I2C Bus 1 (3.3V) · No Arduino</p>
          <h1 className="section-title">
            Hardware topology &amp; <em>calibration.</em>
          </h1>
          <p className="section-desc">
            Pinouts and budgets mapped directly from <code>hardware_pins.yaml</code> and{" "}
            <code>calibration_offsets.json</code>. Physical Pi 4 bus measurements remain honestly
            flagged as <code>pending_hardware_run</code>.
          </p>
        </div>
      </div>

      {/* Interactive 3D Pi 4 PCB & Camera Fly-To */}
      <div className="hw-grid" style={{ marginBottom: 24 }}>
        <div className="instrument-panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "center", gap: 12, marginBottom: 14, flexWrap: "wrap" }}>
            <div>
              <h2 style={{ fontSize: 17 }}>Interactive 3D I2C Bus 1 PCB</h2>
              <p className="metric-control-hint">Click any 3D chip or button below to fly the camera to that sensor.</p>
            </div>
            <StatusTag status="PENDING_HARDWARE" customLabel="Pi 4 Run: Pending" />
          </div>

          <HardwarePcb3D selectedId={selectedId} onSelect={setSelectedId} />

          <div className="preset-strip" style={{ marginTop: 16, marginBottom: 0, gap: 6 }}>
            {HARDWARE_NODES.map((node) => (
              <button
                key={node.id}
                type="button"
                className={`preset-btn${node.id === selectedId ? " is-active" : ""}`}
                style={{ padding: "5px 11px", fontSize: 12 }}
                onClick={() => setSelectedId(node.id)}
              >
                {node.id === "max30205" ? "MAX30205" : node.id === "camera" ? "PiCam / USB" : node.name}
              </button>
            ))}
          </div>
        </div>

        <aside className="instrument-panel" aria-live="polite">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, marginBottom: 12 }}>
            <div>
              <h2 style={{ fontSize: 21 }}>{selected.name}</h2>
              <p className="metric-control-hint">{selected.subsystem}</p>
            </div>
            <StatusTag status={selected.status} />
          </div>
          <p style={{ fontSize: 13.5, color: "var(--fg-secondary)", lineHeight: 1.6, marginBottom: 16 }}>
            {selected.role}
          </p>
          <div style={{ borderTop: "1px solid var(--line)" }}>
            {[
              ["Address / Port", selected.address],
              ["Interface", selected.interfaceType],
              ["Sample Rate", selected.sampleRate],
              ["Period Budget", selected.periodBudget],
              ["GPIO / Pins", selected.gpioPins],
              ["Reference Device", selected.referenceDevice],
              ["Calibration Routine", selected.calibrationFn],
              ["Measured Pi 4 Latency", selected.measuredLatency]
            ].map(([k, v]) => (
              <div
                key={k}
                style={{
                  display: "flex",
                  justifyContent: "space-between",
                  gap: 14,
                  padding: "10px 0",
                  borderBottom: "1px solid var(--line-subtle)",
                  fontSize: 12.5
                }}
              >
                <span style={{ color: "var(--fg-muted)" }}>{k}</span>
                <span className="mono" style={{ textAlign: "right", color: "#FFFFFF" }}>{v}</span>
              </div>
            ))}
          </div>
        </aside>
      </div>

      <div className="charts-grid-2" style={{ marginBottom: 24 }}>
        <div className="instrument-panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10 }}>
            <div>
              <h2 style={{ fontSize: 17 }}>Measured SQLite Enqueue Latency</h2>
              <p className="metric-control-hint">Host OfflineSyncQueue ({SQLITE_LATENCY.sampleCount} writes, WAL mode, 0% loss)</p>
            </div>
            <StatusTag status="VERIFIED" customLabel="Measured Host" />
          </div>
          <div className="chart-box" style={{ height: 220 }}>
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={[...SQLITE_LATENCY.chart]} margin={{ top: 14, right: 12, left: -12, bottom: 0 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                <XAxis dataKey="metric" tick={{ fontSize: 12, fill: "#94A3B8" }} stroke="rgba(255,255,255,0.12)" />
                <YAxis tick={{ fontSize: 11, fill: "#64748B" }} unit=" ms" stroke="rgba(255,255,255,0.12)" />
                <Tooltip contentStyle={DARK_TOOLTIP} formatter={(val: number) => `${val.toFixed(3)} ms`} />
                <Bar dataKey="ms" name="Enqueue Latency" fill="#14B8A6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </div>

        <div className="instrument-panel">
          <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 10, marginBottom: 12 }}>
            <div>
              <h2 style={{ fontSize: 17 }}>Calibration Offsets Snapshot</h2>
              <p className="metric-control-hint"><code>config/calibration_offsets.json</code></p>
            </div>
            <StatusTag status="PENDING_HARDWARE" customLabel="Uncalibrated" />
          </div>
          <pre className="formula-bar" style={{ margin: 0, maxHeight: 230, overflow: "auto", lineHeight: 1.55 }}>
            {JSON.stringify(CALIBRATION_SNAPSHOT, null, 2)}
          </pre>
        </div>
      </div>

      <div className="instrument-flush">
        <div className="data-table-wrap">
          <table className="data-table">
            <thead>
              <tr>
                <th>Protocol Stage</th>
                <th>Configured Window</th>
                <th>Purpose</th>
              </tr>
            </thead>
            <tbody>
              {TIMING_BUDGET.map((row) => (
                <tr key={row.stage}>
                  <td><strong>{row.stage}</strong></td>
                  <td className="mono">{row.seconds} s</td>
                  <td>{row.note}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
