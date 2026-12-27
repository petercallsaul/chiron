import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import gsap from "gsap";
import { ScrollTrigger } from "gsap/ScrollTrigger";
import {
  Activity,
  ArrowRight,
  BarChart3,
  Cpu,
  FileCheck2,
  Layers,
  ShieldCheck
} from "lucide-react";
import { HEADLINE_METRICS, TIMING_BUDGET } from "../data/chironData";
import { ChironScene3D } from "../components/ChironScene3D";
import { CountUpValue } from "../components/CountUpValue";
import { LiveEcgCanvas } from "../components/LiveEcgCanvas";
import { StatusTag } from "../components/StatusTag";

gsap.registerPlugin(ScrollTrigger);

const ROUTE_ROWS = [
  {
    to: "/simulator",
    icon: Activity,
    title: "6-Stage Screening Console",
    desc: "Live ECG, 4–12 Hz FFT spectrum, and 3D C1–C5 optical reticle driven by the exact fusion engine rules across all 7 scenarios."
  },
  {
    to: "/benchmarks",
    icon: BarChart3,
    title: "ML Benchmarks & Data Studio",
    desc: "UTA-RLDD 5-fold CV (84.63%), WESAD 15-subject LOSO (86.42%), dark interactive confusion matrices, and synthetic C6 rPPG evaluation."
  },
  {
    to: "/hardware",
    icon: Cpu,
    title: "Interactive 3D Pi 4 PCB",
    desc: "Click physical 3D chips on the custom I2C Bus 1 board (0x48, 0x49/0x5A, 0x57, 0x68) to fly the camera and inspect specs."
  },
  {
    to: "/evidence",
    icon: FileCheck2,
    title: "REQ-1..REQ-8 Evidence Matrix",
    desc: "Filter measurable engineering requirements by verification state, scenario outcomes, and peer-reviewed dataset citations."
  }
] as const;

const EXPLODE_LAYERS = [
  {
    title: "Sapphire Optical Lens & MAX30102",
    spec: "0x57 · 100 Hz · Clearcoat Iridescent Dome",
    desc: "Low-voltage optical emitter captures contact PPG pulse rate, SpO2, and blood volume pulse beneath a sealed smoked-glass cap."
  },
  {
    title: "Matte-Black Multi-Sensor I2C PCB",
    spec: "0x68 MPU6050 · 0x48 ADS1115 + AD8232 · Gold Traces",
    desc: "Hosts the 100 Hz 6-DoF gyro FFT tremor sensor, 16-bit ECG digitization (125 Hz), and 24 gold contact perimeter pads."
  },
  {
    title: "Anodized Wristband & Optical Cradle",
    spec: "<= 5.0V DC / 15W · 3.3V Logic · Zero Raw Storage",
    desc: "Non-invasive, battery-powered chassis engineered for rapid 90-second scrub-room screening before surgical entry."
  }
] as const;

export function OverviewPage() {
  const scopeRef = useRef<HTMLDivElement | null>(null);
  const explodeBandRef = useRef<HTMLElement | null>(null);
  const [tierFocus, setTierFocus] = useState<"edge" | "cloud">("edge");
  const [heroExplode, setHeroExplode] = useState<number>(0);
  const [manualToggle, setManualToggle] = useState<boolean>(false);
  const [cameraMode, setCameraMode] = useState<"hero" | "optical" | "pcb" | "explode">("hero");

  useEffect(() => {
    document.title = "Chiron — 3D Pre-Operation Surgeon Readiness Screening";
  }, []);

  useEffect(() => {
    const scope = scopeRef.current;
    if (!scope) return;
    const reduced =
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      document.documentElement.dataset.motion === "reduced";
    if (reduced) return;

    const ctx = gsap.context(() => {
      gsap.from(".hero-reveal", {
        y: 26,
        opacity: 0,
        duration: 0.78,
        stagger: 0.08,
        ease: "power3.out",
        clearProps: "transform,opacity"
      });

      // Scroll-scrubbed 3D layer explosion across the hardware story band
      if (explodeBandRef.current) {
        ScrollTrigger.create({
          trigger: explodeBandRef.current,
          start: "top 80%",
          end: "bottom 35%",
          scrub: 0.5,
          onUpdate: (self) => {
            if (!manualToggle) {
              setHeroExplode(Number(self.progress.toFixed(3)));
            }
          }
        });
      }

      // Smooth scroll-linked section reveals
      gsap.utils.toArray<HTMLElement>(".scroll-reveal").forEach((el) => {
        gsap.from(el, {
          y: 28,
          opacity: 0,
          duration: 0.7,
          ease: "power3.out",
          clearProps: "transform,opacity",
          scrollTrigger: {
            trigger: el,
            start: "top 86%",
            once: true
          }
        });
      });
    }, scope);

    return () => ctx.revert();
  }, [manualToggle]);

  const toggleExplode = () => {
    setManualToggle(true);
    if (cameraMode === "explode" || heroExplode > 0.5) {
      setCameraMode("hero");
      setHeroExplode(0);
    } else {
      setCameraMode("explode");
      setHeroExplode(1);
    }
  };

  const activeLayerIdx = heroExplode > 0.65 ? 2 : heroExplode > 0.28 ? 1 : 0;

  return (
    <div ref={scopeRef}>
      {/* Full-Viewport Interactive 3D Hero */}
      <section className="hero-stage" style={{ background: "#000000" }} aria-labelledby="hero-heading">
        <ChironScene3D
          explodeProgress={heroExplode}
          heroOffsetX={1.15}
          cameraMode={cameraMode}
        />
        <div
          className="hero-scrim"
          aria-hidden="true"
          style={{
            background:
              "linear-gradient(90deg, rgba(0,0,0,0.92) 0%, rgba(0,0,0,0.68) 36%, rgba(0,0,0,0.06) 66%, rgba(0,0,0,0.22) 100%), linear-gradient(180deg, rgba(0,0,0,0.45) 0%, rgba(0,0,0,0) 24%, rgba(0,0,0,0.18) 70%, #05070A 100%)"
          }}
        />
        <span className="scene3d-hint">Drag 3D model to rotate · Scroll to explode</span>

        <div className="hero-content" style={{ pointerEvents: "none" }}>
          <p className="hero-eyebrow hero-reveal">
            <span className="live-dot" aria-hidden="true" />
            STEM Egypt Capstone · Pathway C · 2026–2027
          </p>
          <h1 id="hero-heading" className="hero-title hero-reveal">
            Readiness before <em>every incision.</em>
          </h1>
          <p className="hero-lede hero-reveal">
            Real-time 3D inspection of the 90-second pre-operative wearable &amp; optical kiosk:
            Raspberry Pi 4 I2C telemetry, computer vision, and deterministic clinical fusion.
          </p>
          <div className="hero-cta-row hero-reveal" style={{ pointerEvents: "auto" }}>
            <Link to="/simulator" className="btn-primary">
              Launch Simulator
              <ArrowRight size={15} strokeWidth={2} aria-hidden="true" />
            </Link>
            <button type="button" className="btn-secondary" onClick={toggleExplode}>
              <Layers size={15} strokeWidth={1.75} aria-hidden="true" />
              {cameraMode === "explode" || heroExplode > 0.5 ? "Assemble 3D" : "Explode 3D"}
            </button>
          </div>
          <div className="tab-strip hero-reveal" style={{ pointerEvents: "auto", width: "fit-content" }} role="group" aria-label="3D camera focus presets">
            {[
              { id: "hero", label: "Assembled" },
              { id: "optical", label: "Optical Dome" },
              { id: "pcb", label: "I2C PCB" },
              { id: "explode", label: "Exploded" }
            ].map((p) => (
              <button
                key={p.id}
                type="button"
                className={`tab-btn${cameraMode === p.id ? " is-active" : ""}`}
                style={{ padding: "5px 12px", minHeight: 30, fontSize: 11.5 }}
                onClick={() => {
                  setManualToggle(true);
                  setCameraMode(p.id as "hero" | "optical" | "pcb" | "explode");
                  setHeroExplode(p.id === "explode" ? 1 : p.id === "pcb" ? 0.68 : p.id === "optical" ? 0.42 : 0);
                }}
              >
                {p.label}
              </button>
            ))}
          </div>
        </div>

        {/* Pinned Bottom Telemetry Strip */}
        <div className="hero-telemetry-bar hero-reveal">
          <div className="hero-telemetry-inner">
            {HEADLINE_METRICS.map((m) => (
              <Link key={m.id} to={m.route} className="hero-stat">
                <span className="hero-stat-val"><CountUpValue value={m.value} /></span>
                <span className="hero-stat-label">{m.label}</span>
                <span className="hero-stat-tag">
                  {m.status === "CONFIG_AUDITED" ? "Config Audited" : "Verified"}
                </span>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Scroll-Driven Exploded 3D Layer Story */}
      <section className="container" ref={explodeBandRef}>
        <div className="explode-story scroll-reveal">
          <div style={{ display: "flex", flexDirection: "column", gap: 18 }}>
            <div>
              <p className="kicker">Exploded Hardware Architecture</p>
              <h2 className="section-title">
                Three precision layers. <em>Zero raw storage.</em>
              </h2>
              <p className="section-desc">
                Drag the separation control or scroll past this chapter to pull apart the sapphire
                optical dome, multi-sensor I2C PCB, and anodized wrist cradle.
              </p>
            </div>

            <div style={{ display: "flex", alignItems: "center", gap: 14 }}>
              <input
                type="range"
                min={0}
                max={1}
                step={0.01}
                value={heroExplode}
                aria-label="Explode 3D hardware layers"
                className="metric-range"
                style={{
                  maxWidth: 260,
                  background: `linear-gradient(90deg, #14B8A6 0%, #14B8A6 ${heroExplode * 100}%, rgba(255,255,255,0.14) ${heroExplode * 100}%, rgba(255,255,255,0.14) 100%)`
                }}
                onChange={(e) => {
                  setManualToggle(true);
                  setHeroExplode(Number(e.target.value));
                }}
              />
              <span className="mono" style={{ fontSize: 12, color: "var(--accent)" }}>
                {Math.round(heroExplode * 100)}% exploded
              </span>
            </div>

            <div>
              {EXPLODE_LAYERS.map((layer, idx) => (
                <div
                  key={layer.title}
                  className={`explode-callout${activeLayerIdx === idx ? " is-active" : ""}`}
                >
                  <span className="mono" style={{ fontSize: 10.5, color: "var(--accent)" }}>
                    {layer.spec}
                  </span>
                  <strong>{layer.title}</strong>
                  <span>{layer.desc}</span>
                </div>
              ))}
            </div>
          </div>

          <div className="explode-canvas-box">
            <img
              src={`${import.meta.env.BASE_URL}media/hero-device.jpg`}
              alt="Chiron studio wearable macro photograph"
              style={{
                width: "100%",
                height: "100%",
                objectFit: "cover",
                objectPosition: "68% center",
                transform: `scale(${1 + heroExplode * 0.08}) translateY(${-heroExplode * 10}px)`,
                transition: "transform 180ms ease-out"
              }}
            />
            <div
              style={{
                position: "absolute",
                inset: 0,
                background: "linear-gradient(180deg, rgba(5,7,10,0.08) 0%, rgba(5,7,10,0.68) 100%)",
                pointerEvents: "none"
              }}
            />
            <div
              style={{
                position: "absolute",
                left: 22,
                bottom: 20,
                right: 22,
                display: "flex",
                justifyContent: "space-between",
                alignItems: "center",
                fontFamily: "var(--font-mono)",
                fontSize: 11,
                color: "rgba(244,246,248,0.82)"
              }}
            >
              <span>CHIRON-W1 · LOW-VOLTAGE &lt;= 5.0V</span>
              <Link to="/hardware" style={{ color: "var(--accent)", display: "inline-flex", alignItems: "center", gap: 4 }}>
                Open 3D PCB <ArrowRight size={13} aria-hidden="true" />
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Live Waveform Preview & Dual-Tier Architecture */}
      <section className="band scroll-reveal">
        <div className="container">
          <div className="section-header">
            <div>
              <p className="kicker">Architecture &amp; Signal Pipeline</p>
              <h2 className="section-title">
                Offline-first edge. <em>Deterministic safety.</em>
              </h2>
              <p className="section-desc">
                Every physiological reading passes through local rule-based overrides on a
                Raspberry Pi 4 kiosk before queuing numeric scalars to Cloud Firestore.
              </p>
            </div>
            <div className="tab-strip" role="tablist" aria-label="Architecture tier">
              <button
                type="button"
                role="tab"
                aria-selected={tierFocus === "edge"}
                className={`tab-btn${tierFocus === "edge" ? " is-active" : ""}`}
                onClick={() => setTierFocus("edge")}
              >
                Tier 1: Edge Kiosk
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tierFocus === "cloud"}
                className={`tab-btn${tierFocus === "cloud" ? " is-active" : ""}`}
                onClick={() => setTierFocus("cloud")}
              >
                Tier 2: Cloud Alerting
              </button>
            </div>
          </div>

          <div className="showcase-split">
            <div style={{ display: "flex", flexDirection: "column", gap: 16 }}>
              <LiveEcgCanvas hrBpm={70} hrvMs={56} spo2Pct={98.5} compact />
              <div className="instrument-panel" style={{ padding: 18 }}>
                <svg viewBox="0 0 640 210" width="100%" role="img" aria-label="Dual-tier architecture" style={{ display: "block" }}>
                  <rect x="10" y="14" width="372" height="182" rx="10" fill="#070A0E" stroke={tierFocus === "edge" ? "#14B8A6" : "rgba(255,255,255,0.12)"} strokeWidth={tierFocus === "edge" ? 1.5 : 1} />
                  <text x="26" y="38" fontSize="10" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">TIER 1 · RASPBERRY PI 4 (127.0.0.1:8765)</text>
                  <rect x="26" y="54" width="150" height="50" rx="6" fill="rgba(255,255,255,0.03)" stroke="rgba(255,255,255,0.14)" />
                  <text x="38" y="75" fontSize="11.5" fontWeight="600" fill="#FFFFFF">I2C Bus 1 Sensors</text>
                  <text x="38" y="92" fontSize="9.5" fill="#14B8A6" fontFamily="JetBrains Mono, monospace">0x68 0x57 0x48 0x49</text>
                  <rect x="26" y="118" width="150" height="50" rx="6" fill="rgba(255,255,255,0.03)" stroke="rgba(255,255,255,0.14)" />
                  <text x="38" y="139" fontSize="11.5" fontWeight="600" fill="#FFFFFF">Optical CV (C1–C6)</text>
                  <text x="38" y="156" fontSize="9.5" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">640x480 @ 30 FPS</text>
                  <line x1="176" y1="79" x2="210" y2="104" stroke="#14B8A6" strokeWidth="1.5" className="bus-flow" />
                  <line x1="176" y1="143" x2="210" y2="118" stroke="#14B8A6" strokeWidth="1.5" className="bus-flow" />
                  <rect x="210" y="58" width="156" height="106" rx="6" fill="rgba(20,184,166,0.08)" stroke="rgba(20,184,166,0.4)" />
                  <text x="224" y="84" fontSize="11.5" fontWeight="600" fill="#FFFFFF">Python Sidecar</text>
                  <text x="224" y="104" fontSize="9.5" fill="#CBD5E1" fontFamily="JetBrains Mono, monospace">FastAPI + WS</text>
                  <text x="224" y="121" fontSize="9.5" fill="#CBD5E1" fontFamily="JetBrains Mono, monospace">Fusion Engine</text>
                  <text x="224" y="138" fontSize="9.5" fill="#2DD4BF" fontFamily="JetBrains Mono, monospace">SQLite WAL Queue</text>
                  <line x1="382" y1="105" x2="430" y2="105" stroke="#14B8A6" strokeWidth="1.6" className="bus-flow" />
                  <text x="392" y="95" fontSize="8.5" fill="#2DD4BF" fontFamily="JetBrains Mono, monospace">TLS</text>
                  <rect x="430" y="14" width="200" height="182" rx="10" fill="#070A0E" stroke={tierFocus === "cloud" ? "#14B8A6" : "rgba(255,255,255,0.12)"} strokeWidth={tierFocus === "cloud" ? 1.5 : 1} />
                  <text x="446" y="38" fontSize="10" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">TIER 2 · FIREBASE</text>
                  <rect x="446" y="54" width="168" height="48" rx="6" fill="rgba(255,255,255,0.03)" stroke="rgba(255,255,255,0.14)" />
                  <text x="458" y="74" fontSize="11.5" fontWeight="600" fill="#FFFFFF">Cloud Firestore</text>
                  <text x="458" y="90" fontSize="9.5" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">RBAC + Schema Rules</text>
                  <rect x="446" y="116" width="168" height="48" rx="6" fill="rgba(255,255,255,0.03)" stroke="rgba(255,255,255,0.14)" />
                  <text x="458" y="136" fontSize="11.5" fontWeight="600" fill="#FFFFFF">Cloud Functions v2</text>
                  <text x="458" y="152" fontSize="9.5" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">FCM Push + SMTP</text>
                </svg>
              </div>
            </div>

            <div style={{ display: "flex", flexDirection: "column", gap: 20 }}>
              <h3 style={{ fontSize: 22 }}>
                {tierFocus === "edge"
                  ? "Edge Kiosk & Zero-Loss Buffering"
                  : "Cloud Firestore & Automated Escalation"}
              </h3>
              <ul style={{ paddingLeft: 18, display: "flex", flexDirection: "column", gap: 10, color: "var(--fg-secondary)", fontSize: 14.5, lineHeight: 1.55 }}>
                {tierFocus === "edge" ? (
                  <>
                    <li>Built on <strong>Raspberry Pi 4 Model B</strong> (64-bit Linux, zero Arduino) plus Windows x64 mock mode.</li>
                    <li>Samples 100 Hz IMU/PPG, 125 Hz ADS1115 ECG, 5 Hz skin temperature, and 30 FPS facial/hand geometry.</li>
                    <li>Enqueues every verdict to <strong>WAL-mode SQLite</strong> (median <code>4.947 ms</code>, 0% loss across dropouts).</li>
                    <li>Exposes local REST + 10 Hz WebSocket streams strictly on <code>127.0.0.1:8765</code>.</li>
                  </>
                ) : (
                  <>
                    <li>Persists numeric scalars across <code>surgeons</code>, <code>assessments</code>, <code>alerts</code>, and <code>on_call_roster</code>.</li>
                    <li><code>onChironUnfitAlertCreated</code> dispatches deduplicated multicast FCM push and SMTP alerts.</li>
                    <li>Automatically selects a specialty-matched on-call peer replacement for non-punitive coverage.</li>
                    <li>Never persists raw facial video or continuous ECG waveforms in SQLite, logs, or Firestore.</li>
                  </>
                )}
              </ul>
              <div className="notice-line">
                <ShieldCheck size={18} strokeWidth={1.75} style={{ color: "var(--accent)", flexShrink: 0, marginTop: 2 }} aria-hidden="true" />
                <div>
                  <strong>Non-Diagnostic Boundary:</strong> Decision-support tool only — not a
                  medical diagnostic device, does not diagnose chronic disease, low-voltage safe (
                  <code>&lt;= 5.0V DC / 15W</code>).
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Protocol Timing Rail */}
      <section className="band-compact scroll-reveal">
        <div className="container">
          <div className="section-header" style={{ marginBottom: 24 }}>
            <div>
              <p className="kicker">Protocol Timing Budget</p>
              <h2 className="section-title" style={{ fontSize: "clamp(1.5rem, 2.6vw, 2.1rem)" }}>
                80 s acquisition + 10 s safety margin
              </h2>
            </div>
            <StatusTag status="CONFIG_AUDITED" customLabel="1.0x Pi 4: Pending Run" />
          </div>
          <div className="timing-rail" role="img" aria-label="90 second protocol time allocation bar">
            {TIMING_BUDGET.map((seg, idx) => (
              <div
                key={seg.stage}
                className="timing-seg"
                style={{
                  width: `${(seg.seconds / 90) * 100}%`,
                  background:
                    idx === 1 ? "#0F766E" : idx === 2 ? "#1E293B" : idx === 3 ? "#334155" : "rgba(255,255,255,0.12)"
                }}
              >
                {seg.seconds}s
              </div>
            ))}
          </div>
          <div className="timing-legend">
            {TIMING_BUDGET.map((seg) => (
              <div key={seg.stage} className="timing-item">
                <strong style={{ fontSize: 13.5, color: "#FFFFFF" }}>{seg.stage}</strong>
                <span className="mono" style={{ fontSize: 12, color: "var(--accent)" }}>{seg.seconds} s</span>
                <span style={{ fontSize: 12.5, color: "var(--fg-muted)" }}>{seg.note}</span>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Editorial Route Ledger */}
      <section className="band scroll-reveal" style={{ borderBottom: 0 }}>
        <div className="container">
          <div className="section-header">
            <div>
              <p className="kicker">Evaluation Modules</p>
              <h2 className="section-title">
                Inspect every layer <em>directly.</em>
              </h2>
            </div>
          </div>
          <div className="route-rows">
            {ROUTE_ROWS.map((row) => {
              const Icon = row.icon;
              return (
                <Link key={row.to} to={row.to} className="route-row">
                  <Icon size={22} strokeWidth={1.6} className="route-row-icon" aria-hidden="true" />
                  <div>
                    <h3 className="route-row-title">{row.title}</h3>
                    <p className="route-row-desc">{row.desc}</p>
                  </div>
                  <span className="route-row-action">
                    Open <ArrowRight size={14} aria-hidden="true" />
                  </span>
                </Link>
              );
            })}
          </div>
        </div>
      </section>
    </div>
  );
}
