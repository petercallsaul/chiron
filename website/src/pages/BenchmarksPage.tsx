import { useEffect, useState } from "react";
import { ArrowUpRight } from "lucide-react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis
} from "recharts";
import {
  FATIGUE_MODEL_SUMMARY,
  FIGURE_GALLERY,
  RPPG_BENCHMARK,
  STRESS_MODEL_SUMMARY
} from "../data/chironData";
import { StatusTag } from "../components/StatusTag";
import { FigureDialog } from "../components/FigureDialog";

type BenchTab = "executive" | "fatigue" | "stress" | "rppg";

const DARK_TOOLTIP = {
  backgroundColor: "#0B0F14",
  border: "1px solid rgba(255,255,255,0.16)",
  borderRadius: 8,
  color: "#F4F6F8",
  fontSize: 12,
  fontFamily: "JetBrains Mono, monospace"
};

export function BenchmarksPage({
  onModalStateChange
}: {
  onModalStateChange: (open: boolean) => void;
}) {
  const [tab, setTab] = useState<BenchTab>("executive");
  const [selectedFatigueCell, setSelectedFatigueCell] = useState(0);
  const [selectedStressCell, setSelectedStressCell] = useState(0);
  const [activeFigure, setActiveFigure] = useState<(typeof FIGURE_GALLERY)[number] | null>(null);

  useEffect(() => {
    document.title = "Benchmarks — Chiron Pre-Op Screening";
  }, []);

  useEffect(() => {
    onModalStateChange(activeFigure !== null);
  }, [activeFigure, onModalStateChange]);

  const fatCell = FATIGUE_MODEL_SUMMARY.confusionMatrix.cells[selectedFatigueCell];
  const strCell = STRESS_MODEL_SUMMARY.confusionBinary.cells[selectedStressCell];

  return (
    <div className="subpage-wrap">
      <div className="section-header" style={{ marginBottom: 28 }}>
        <div>
          <p className="kicker">Verified Real Datasets · 2026-11-30</p>
          <h1 className="section-title">
            Model Benchmarks &amp; <em>Data Studio.</em>
          </h1>
          <p className="section-desc">
            Interactive dark-mode telemetry rebuilt directly from{" "}
            <code>model_benchmarks_summary.json</code> and CSV fold outputs. Original matplotlib
            report SVGs are archived cleanly below for audit inspection.
          </p>
        </div>

        <div className="tab-strip" role="tablist" aria-label="Benchmark view">
          {[
            { id: "executive", label: "Executive" },
            { id: "fatigue", label: "UTA-RLDD Fatigue" },
            { id: "stress", label: "WESAD Stress" },
            { id: "rppg", label: "C6 rPPG" }
          ].map((item) => (
            <button
              key={item.id}
              type="button"
              role="tab"
              aria-selected={tab === item.id}
              className={`tab-btn${tab === item.id ? " is-active" : ""}`}
              onClick={() => setTab(item.id as BenchTab)}
            >
              {item.label}
            </button>
          ))}
        </div>
      </div>

      {/* Executive View */}
      {tab === "executive" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 32 }}>
          <div className="kpi-strip">
            <div className="kpi-cell">
              <span className="kpi-label">Fatigue Accuracy</span>
              <span className="kpi-val">84.63%</span>
              <span className="kpi-note">Target &gt;= 80.0% · ROC AUC 0.912</span>
            </div>
            <div className="kpi-cell">
              <span className="kpi-label">Stress Accuracy (LOSO)</span>
              <span className="kpi-val">86.42%</span>
              <span className="kpi-note">3-Class 84.61% · ROC AUC 0.924</span>
            </div>
            <div className="kpi-cell">
              <span className="kpi-label">Evaluated Windows</span>
              <span className="kpi-val">3,361</span>
              <span className="kpi-note">1,210 UTA-RLDD + 2,151 WESAD</span>
            </div>
            <div className="kpi-cell">
              <span className="kpi-label">Edge Inference</span>
              <span className="kpi-val">&lt; 3.0 ms</span>
              <span className="kpi-note">Fatigue &lt; 1.5 ms · Stress &lt; 3.0 ms</span>
            </div>
          </div>

          <div className="charts-grid-2">
            <div className="instrument-panel">
              <h2 style={{ fontSize: 17 }}>UTA-RLDD Baseline vs. Soft-Voting Ensemble</h2>
              <p className="metric-control-hint">+21.1% accuracy gain · FNR cut 55.1% relative.</p>
              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={[...FATIGUE_MODEL_SUMMARY.baselineVsEnsemble]} margin={{ top: 14, right: 12, left: -12, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="metric" tick={{ fontSize: 11, fill: "#94A3B8" }} stroke="rgba(255,255,255,0.12)" />
                    <YAxis domain={[0, 100]} tick={{ fontSize: 11, fill: "#64748B" }} unit="%" stroke="rgba(255,255,255,0.12)" />
                    <Tooltip contentStyle={DARK_TOOLTIP} formatter={(val: number) => `${val.toFixed(2)}%`} />
                    <Legend wrapperStyle={{ fontSize: 12, color: "#CBD5E1" }} />
                    <Bar dataKey="baseline" name="Baseline" fill="rgba(255,255,255,0.22)" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="ensemble" name="Ensemble" fill="#14B8A6" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="instrument-panel">
              <h2 style={{ fontSize: 17 }}>WESAD 15-Subject LOSO Accuracy</h2>
              <p className="metric-control-hint">Atypical low-reactivity responder S10 (58.4%) highlighted in amber.</p>
              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={[...STRESS_MODEL_SUMMARY.losoSubjects]} margin={{ top: 14, right: 12, left: -12, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="subject" tick={{ fontSize: 10.5, fill: "#94A3B8" }} stroke="rgba(255,255,255,0.12)" />
                    <YAxis domain={[40, 100]} tick={{ fontSize: 11, fill: "#64748B" }} unit="%" stroke="rgba(255,255,255,0.12)" />
                    <Tooltip contentStyle={DARK_TOOLTIP} formatter={(val: number) => `${val.toFixed(1)}%`} />
                    <Bar dataKey="accuracy" name="LOSO Accuracy" radius={[3, 3, 0, 0]}>
                      {STRESS_MODEL_SUMMARY.losoSubjects.map((entry) => (
                        <Cell key={entry.subject} fill={entry.accuracy < 75 ? "#F59E0B" : "#14B8A6"} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="instrument-flush">
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Dimension</th>
                    <th>UTA-RLDD Fatigue Classifier</th>
                    <th>WESAD Stress Classifier</th>
                    <th>Target</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  <tr>
                    <td><strong>Architecture</strong></td>
                    <td>Soft-Voting Ensemble (RF + ExtraTrees + HistGB)</td>
                    <td>Balanced Random Forest (100 Trees)</td>
                    <td>Interpretable</td>
                    <td><StatusTag status="VERIFIED" /></td>
                  </tr>
                  <tr>
                    <td><strong>Validation</strong></td>
                    <td>5-Fold StratifiedGroupKFold (40 subjects)</td>
                    <td>Leave-One-Subject-Out (15 subjects)</td>
                    <td>Subject-Independent</td>
                    <td><StatusTag status="VERIFIED" /></td>
                  </tr>
                  <tr>
                    <td><strong>Accuracy</strong></td>
                    <td className="mono"><strong>84.63%</strong> (CV 83.56%)</td>
                    <td className="mono"><strong>86.42%</strong> (3-Class 84.61%)</td>
                    <td className="mono">&gt;= 80.0%</td>
                    <td><StatusTag status="VERIFIED" /></td>
                  </tr>
                  <tr>
                    <td><strong>Recall / Specificity</strong></td>
                    <td className="mono">86.94% / 82.31%</td>
                    <td className="mono">85.02% / 88.52%</td>
                    <td className="mono">&gt;= 80.0%</td>
                    <td><StatusTag status="VERIFIED" /></td>
                  </tr>
                  <tr>
                    <td><strong>FNR</strong></td>
                    <td className="mono">13.06%</td>
                    <td className="mono">18.48%</td>
                    <td>Rule-bounded</td>
                    <td><StatusTag status="CONFIG_AUDITED" customLabel="Clinical Bound" /></td>
                  </tr>
                  <tr>
                    <td><strong>ROC AUC / PR AP</strong></td>
                    <td className="mono">0.912 / 0.906</td>
                    <td className="mono">0.924 / 0.897</td>
                    <td className="mono">&gt;= 0.850</td>
                    <td><StatusTag status="VERIFIED" /></td>
                  </tr>
                </tbody>
              </table>
            </div>
          </div>

          {/* Clean Archival Ledger for the 11 Raw Report SVGs */}
          <section aria-labelledby="artifacts-heading">
            <div className="section-header" style={{ marginBottom: 16 }}>
              <div>
                <p className="kicker">Audit Archive</p>
                <h2 id="artifacts-heading" style={{ fontSize: 20 }}>
                  Original Repository SVG Plots (11 Files)
                </h2>
              </div>
            </div>
            <div className="instrument-flush">
              {FIGURE_GALLERY.map((fig) => (
                <button
                  key={fig.id}
                  type="button"
                  className="artifact-row"
                  onClick={() => setActiveFigure(fig)}
                >
                  <div>
                    <strong style={{ display: "block", fontSize: 14, color: "#FFFFFF" }}>{fig.title}</strong>
                    <span style={{ fontSize: 12.5, color: "var(--fg-muted)" }}>{fig.caption}</span>
                  </div>
                  <span className="mono" style={{ display: "inline-flex", alignItems: "center", gap: 6, fontSize: 11.5, color: "var(--accent)", whiteSpace: "nowrap" }}>
                    {fig.category} · Inspect
                    <ArrowUpRight size={14} aria-hidden="true" />
                  </span>
                </button>
              ))}
            </div>
          </section>
        </div>
      )}

      {/* UTA-RLDD Fatigue Deep Dive */}
      {tab === "fatigue" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <div className="charts-grid-2">
            <div className="instrument-panel">
              <h2 style={{ fontSize: 17 }}>5-Fold Subject-Independent CV (40 Subjects)</h2>
              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={[...FATIGUE_MODEL_SUMMARY.cvFolds]} margin={{ top: 14, right: 12, left: -12, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="fold" tick={{ fontSize: 12, fill: "#94A3B8" }} stroke="rgba(255,255,255,0.12)" />
                    <YAxis domain={[60, 100]} tick={{ fontSize: 11, fill: "#64748B" }} unit="%" stroke="rgba(255,255,255,0.12)" />
                    <Tooltip contentStyle={DARK_TOOLTIP} formatter={(val: number) => `${val.toFixed(1)}%`} />
                    <Legend wrapperStyle={{ fontSize: 12 }} />
                    <Bar dataKey="accuracy" name="Accuracy" fill="#14B8A6" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="recall" name="Recall" fill="#E2E8F0" radius={[3, 3, 0, 0]} />
                    <Bar dataKey="f1" name="F1 Score" fill="rgba(255,255,255,0.28)" radius={[3, 3, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="instrument-panel">
              <h2 style={{ fontSize: 17 }}>Biomarker Feature Importance</h2>
              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    layout="vertical"
                    data={[...FATIGUE_MODEL_SUMMARY.featureImportance]}
                    margin={{ top: 8, right: 24, left: 28, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis type="number" tick={{ fontSize: 11, fill: "#64748B" }} unit="%" stroke="rgba(255,255,255,0.12)" />
                    <YAxis type="category" dataKey="feature" width={115} tick={{ fontSize: 11, fill: "#CBD5E1" }} stroke="rgba(255,255,255,0.12)" />
                    <Tooltip contentStyle={DARK_TOOLTIP} formatter={(val: number) => `${val.toFixed(2)}%`} />
                    <Bar dataKey="importance" name="Importance" fill="#14B8A6" radius={[0, 3, 3, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="instrument-panel">
            <h2 style={{ fontSize: 17, marginBottom: 6 }}>Interactive Binary Confusion Matrix</h2>
            <p className="metric-control-hint" style={{ display: "block", marginBottom: 16 }}>
              Select any cell to inspect its clinical impact (1,210 UTA-RLDD windows).
            </p>
            <div className="cm-grid-2">
              <div />
              <div className="cm-axis">Pred: Alert</div>
              <div className="cm-axis">Pred: Drowsy</div>
              <div className="cm-axis">True: Alert</div>
              {FATIGUE_MODEL_SUMMARY.confusionMatrix.cells.slice(0, 2).map((cell, i) => (
                <button
                  key={cell.tag}
                  type="button"
                  className={`cm-cell${cell.row === cell.col ? " is-diag" : ""}${selectedFatigueCell === i ? " is-selected" : ""}`}
                  onClick={() => setSelectedFatigueCell(i)}
                >
                  <strong>{cell.count}</strong>
                  <span>{cell.pct}% · {cell.tag}</span>
                </button>
              ))}
              <div className="cm-axis">True: Drowsy</div>
              {FATIGUE_MODEL_SUMMARY.confusionMatrix.cells.slice(2, 4).map((cell, idx) => {
                const i = idx + 2;
                return (
                  <button
                    key={cell.tag}
                    type="button"
                    className={`cm-cell${cell.row === cell.col ? " is-diag" : ""}${selectedFatigueCell === i ? " is-selected" : ""}`}
                    onClick={() => setSelectedFatigueCell(i)}
                  >
                    <strong>{cell.count}</strong>
                    <span>{cell.pct}% · {cell.tag}</span>
                  </button>
                );
              })}
            </div>
            <div className="formula-bar">
              <strong>{fatCell.tag}:</strong> {fatCell.count} windows ({fatCell.pct}%) — {fatCell.note}
            </div>
          </div>
        </div>
      )}

      {/* WESAD Stress Deep Dive */}
      {tab === "stress" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <div className="charts-grid-2">
            <div className="instrument-panel">
              <h2 style={{ fontSize: 17 }}>15-Subject LOSO Distribution (S2–S17)</h2>
              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={[...STRESS_MODEL_SUMMARY.losoSubjects]} margin={{ top: 14, right: 12, left: -12, bottom: 0 }}>
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis dataKey="subject" tick={{ fontSize: 11, fill: "#94A3B8" }} stroke="rgba(255,255,255,0.12)" />
                    <YAxis domain={[40, 100]} tick={{ fontSize: 11, fill: "#64748B" }} unit="%" stroke="rgba(255,255,255,0.12)" />
                    <Tooltip contentStyle={DARK_TOOLTIP} formatter={(val: number) => `${val.toFixed(1)}%`} />
                    <Bar dataKey="accuracy" name="LOSO Accuracy" radius={[3, 3, 0, 0]}>
                      {STRESS_MODEL_SUMMARY.losoSubjects.map((entry) => (
                        <Cell key={entry.subject} fill={entry.accuracy < 75 ? "#F59E0B" : "#14B8A6"} />
                      ))}
                    </Bar>
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="instrument-panel">
              <h2 style={{ fontSize: 17 }}>5-Modality Contribution Weights</h2>
              <div className="chart-box">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart
                    layout="vertical"
                    data={[...STRESS_MODEL_SUMMARY.modalities]}
                    margin={{ top: 8, right: 24, left: 42, bottom: 0 }}
                  >
                    <CartesianGrid strokeDasharray="3 3" stroke="rgba(255,255,255,0.06)" />
                    <XAxis type="number" tick={{ fontSize: 11, fill: "#64748B" }} unit="%" stroke="rgba(255,255,255,0.12)" />
                    <YAxis type="category" dataKey="modality" width={132} tick={{ fontSize: 11, fill: "#CBD5E1" }} stroke="rgba(255,255,255,0.12)" />
                    <Tooltip contentStyle={DARK_TOOLTIP} formatter={(val: number) => `${val.toFixed(1)}%`} />
                    <Bar dataKey="weight" name="Contribution" fill="#E2E8F0" radius={[0, 3, 3, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="charts-grid-2">
            <div className="instrument-panel">
              <h2 style={{ fontSize: 17, marginBottom: 14 }}>Binary Clinical Triage Matrix</h2>
              <div className="cm-grid-2">
                <div />
                <div className="cm-axis">Pred: Non-Stress</div>
                <div className="cm-axis">Pred: Stress</div>
                <div className="cm-axis">True: Non-Stress</div>
                {STRESS_MODEL_SUMMARY.confusionBinary.cells.slice(0, 2).map((cell, i) => (
                  <button
                    key={cell.tag}
                    type="button"
                    className={`cm-cell${cell.row === cell.col ? " is-diag" : ""}${selectedStressCell === i ? " is-selected" : ""}`}
                    onClick={() => setSelectedStressCell(i)}
                  >
                    <strong>{cell.count}</strong>
                    <span>{cell.pct}% · {cell.tag}</span>
                  </button>
                ))}
                <div className="cm-axis">True: Stress</div>
                {STRESS_MODEL_SUMMARY.confusionBinary.cells.slice(2, 4).map((cell, idx) => {
                  const i = idx + 2;
                  return (
                    <button
                      key={cell.tag}
                      type="button"
                      className={`cm-cell${cell.row === cell.col ? " is-diag" : ""}${selectedStressCell === i ? " is-selected" : ""}`}
                      onClick={() => setSelectedStressCell(i)}
                    >
                      <strong>{cell.count}</strong>
                      <span>{cell.pct}% · {cell.tag}</span>
                    </button>
                  );
                })}
              </div>
              <div className="formula-bar">
                <strong>{strCell.tag}:</strong> {strCell.count} windows ({strCell.pct}%) — {strCell.note}
              </div>
            </div>

            <div className="instrument-panel">
              <h2 style={{ fontSize: 17, marginBottom: 14 }}>3-Class Matrix (84.61% Acc)</h2>
              <div className="cm-grid-3">
                <div />
                {STRESS_MODEL_SUMMARY.confusion3Class.labels.map((l) => (
                  <div key={l} className="cm-axis">Pred: {l}</div>
                ))}
                {STRESS_MODEL_SUMMARY.confusion3Class.matrix.map((row, rIdx) => (
                  <div key={STRESS_MODEL_SUMMARY.confusion3Class.labels[rIdx]} style={{ display: "contents" }}>
                    <div className="cm-axis">{STRESS_MODEL_SUMMARY.confusion3Class.labels[rIdx]}</div>
                    {row.map((val, cIdx) => (
                      <div key={`${rIdx}-${cIdx}`} className={`cm-cell${rIdx === cIdx ? " is-diag" : ""}`} style={{ cursor: "default" }}>
                        <strong>{val}</strong>
                        {rIdx === cIdx && <span>{STRESS_MODEL_SUMMARY.confusion3Class.recalls[rIdx]}%</span>}
                      </div>
                    ))}
                  </div>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {/* C6 rPPG */}
      {tab === "rppg" && (
        <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
          <div className="notice-line" style={{ borderLeftColor: "var(--warn)" }}>
            <div>
              <strong>Honest Scope:</strong> <StatusTag status={RPPG_BENCHMARK.realDatasetsStatus} />{" "}
              Human video datasets (<strong>UBFC-rPPG</strong> and <strong>PURE</strong>) are not
              executed locally. Metrics below prove bandpass and projection math on deterministic
              RGB simulations (<code>60 / 75 / 110 bpm @ 20 FPS</code>).
            </div>
          </div>

          <div className="instrument-flush">
            <div className="data-table-wrap">
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Method</th>
                    <th>Synthetic MAE</th>
                    <th>Band SNR</th>
                    <th>Host CPU Latency</th>
                    <th>Reference</th>
                    <th>Status</th>
                  </tr>
                </thead>
                <tbody>
                  {RPPG_BENCHMARK.methods.map((row) => (
                    <tr key={row.method}>
                      <td><strong>{row.method}</strong></td>
                      <td className="mono">{row.maeBpm}</td>
                      <td className="mono">{row.snrDb}</td>
                      <td className="mono">{row.cpuLatencyMs}</td>
                      <td>{row.reference}</td>
                      <td><StatusTag status="CODE_VERIFIED" customLabel="Synthetic Only" /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="charts-grid-2">
            <div className="instrument-panel">
              <h2 style={{ fontSize: 17, marginBottom: 10 }}>POS Formulation</h2>
              <div className="formula-bar" style={{ lineHeight: 1.9, marginTop: 0 }}>
                S1(t) = G_n(t) - B_n(t)
                <br />
                S2(t) = G_n(t) + B_n(t) - 2 * R_n(t)
                <br />
                H(t)  = S1(t) + (std(S1) / std(S2)) * S2(t)
                <br />
                Band: {RPPG_BENCHMARK.defaults.bandHz} · Min FPS: {RPPG_BENCHMARK.defaults.minFpsHz} Hz
              </div>
            </div>
            <div className="instrument-panel">
              <h2 style={{ fontSize: 17, marginBottom: 10 }}>Why Default Is Off</h2>
              <ul style={{ paddingLeft: 18, display: "flex", flexDirection: "column", gap: 7, fontSize: 13.5, color: "var(--fg-secondary)" }}>
                {RPPG_BENCHMARK.limitations.map((item) => (
                  <li key={item}>{item}</li>
                ))}
              </ul>
            </div>
          </div>
        </div>
      )}

      <FigureDialog figure={activeFigure} onClose={() => setActiveFigure(null)} />
    </div>
  );
}
