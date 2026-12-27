import { useEffect, useRef } from "react";

interface LiveEcgCanvasProps {
  hrBpm: number;
  hrvMs: number;
  spo2Pct: number;
  compact?: boolean;
  tone?: "ok" | "warn" | "fail";
}

function ecgSample(phase: number): number {
  // Realistic synthetic P-QRS-T wave shape over normalized beat phase [0, 1)
  const p = 0.14 * Math.exp(-Math.pow((phase - 0.16) / 0.032, 2));
  const q = -0.18 * Math.exp(-Math.pow((phase - 0.275) / 0.012, 2));
  const r = 1.0 * Math.exp(-Math.pow((phase - 0.30) / 0.013, 2));
  const s = -0.34 * Math.exp(-Math.pow((phase - 0.325) / 0.014, 2));
  const t = 0.28 * Math.exp(-Math.pow((phase - 0.54) / 0.055, 2));
  return p + q + r + s + t;
}

export function LiveEcgCanvas({
  hrBpm,
  hrvMs,
  spo2Pct,
  compact = false,
  tone = "ok"
}: LiveEcgCanvasProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const propsRef = useRef({ hrBpm, hrvMs, spo2Pct, tone });
  propsRef.current = { hrBpm, hrvMs, spo2Pct, tone };

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const prefersReduced =
      window.matchMedia("(prefers-reduced-motion: reduce)").matches ||
      document.documentElement.dataset.motion === "reduced";

    const getStroke = (t: "ok" | "warn" | "fail") =>
      t === "fail" ? "#F43F5E" : t === "warn" ? "#F59E0B" : "#14B8A6";

    let rafId = 0;
    let offset = 0;
    let lastTime = performance.now();

    const draw = (now: number) => {
      const rect = canvas.getBoundingClientRect();
      if (rect.width === 0 || rect.height === 0) {
        if (!prefersReduced) rafId = window.requestAnimationFrame(draw);
        return;
      }
      const dpr = Math.min(window.devicePixelRatio || 1, 2);
      const w = Math.floor(rect.width * dpr);
      const h = Math.floor(rect.height * dpr);
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }

      const dt = Math.min((now - lastTime) / 1000, 0.05);
      lastTime = now;
      const cur = propsRef.current;
      const beatsPerSec = Math.max(0.55, cur.hrBpm / 60);
      if (!prefersReduced) {
        offset += dt * beatsPerSec * 0.65;
      }

      ctx.clearRect(0, 0, w, h);

      // Subtle precision oscilloscope grid
      ctx.strokeStyle = "rgba(255, 255, 255, 0.045)";
      ctx.lineWidth = 1;
      const stepX = Math.max(24 * dpr, w / 16);
      const stepY = Math.max(20 * dpr, h / 6);
      ctx.beginPath();
      for (let x = 0; x <= w; x += stepX) {
        ctx.moveTo(x, 0);
        ctx.lineTo(x, h);
      }
      for (let y = 0; y <= h; y += stepY) {
        ctx.moveTo(0, y);
        ctx.lineTo(w, y);
      }
      ctx.stroke();

      const baseline = h * 0.62;
      const amp = h * 0.42;
      const visibleBeats = compact ? 3.2 : 2.8;
      const strokeColor = getStroke(cur.tone);

      // Subtle trail fill
      const samples = 240;
      ctx.beginPath();
      for (let i = 0; i <= samples; i++) {
        const u = i / samples;
        const x = u * w;
        const jitter = cur.hrvMs < 25 ? 0.03 * Math.sin(u * 40 + offset * 6) : 0;
        const phase = ((u * visibleBeats + offset + jitter) % 1 + 1) % 1;
        const y = baseline - ecgSample(phase) * amp;
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      }
      ctx.strokeStyle = strokeColor;
      ctx.lineWidth = (compact ? 1.5 : 1.8) * dpr;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.shadowColor = strokeColor;
      ctx.shadowBlur = 10 * dpr;
      ctx.stroke();
      ctx.shadowBlur = 0;

      // Glowing leading dot on the right edge (live sweep head)
      const headPhase = ((visibleBeats + offset) % 1 + 1) % 1;
      const headY = baseline - ecgSample(headPhase) * amp;
      ctx.fillStyle = "#FFFFFF";
      ctx.beginPath();
      ctx.arc(w - 3 * dpr, headY, 2.6 * dpr, 0, Math.PI * 2);
      ctx.fill();

      if (!prefersReduced) {
        rafId = window.requestAnimationFrame(draw);
      }
    };

    rafId = window.requestAnimationFrame(draw);
    return () => window.cancelAnimationFrame(rafId);
  }, [compact]);

  return (
    <div className={`scope-card${compact ? " is-compact" : ""}`}>
      <div className="scope-head">
        <span className="scope-label">
          <span className={`live-dot tone-${tone}`} />
          AD8232 Lead-I ECG
        </span>
        <span className="scope-meta mono">
          {hrBpm.toFixed(0)} bpm · SpO2 {spo2Pct.toFixed(1)}% · HRV {hrvMs.toFixed(0)} ms
        </span>
      </div>
      <canvas
        ref={canvasRef}
        className="scope-canvas"
        role="img"
        aria-label={`Live simulated ECG waveform at ${hrBpm} beats per minute and ${hrvMs} milliseconds HRV`}
      />
    </div>
  );
}
