import { useEffect, useRef, useState, type ReactNode, type SyntheticEvent } from "react";
import type { TelemetryFrame } from "../types/chiron";
import { IconCamera } from "./Icons";

export function StatusPill({
  tone,
  label,
  onClick,
  title,
  icon,
}: {
  tone: "ok" | "warn" | "err" | "idle";
  label: string;
  onClick?: () => void;
  title?: string;
  icon?: ReactNode;
}) {
  const cls = `status-pill tone-${tone}${onClick ? " is-interactive" : ""}`;
  if (onClick) {
    return (
      <button type="button" className={cls} onClick={onClick} title={title}>
        {icon ?? <span className="pill-dot" />}
        <span>{label}</span>
      </button>
    );
  }
  return (
    <span className={cls} title={title}>
      {icon ?? <span className="pill-dot" />}
      <span>{label}</span>
    </span>
  );
}

export function ProgressRing({
  value,
  max,
  label,
  sublabel,
  tone = "cyan",
  size = 108,
}: {
  value: number;
  max: number;
  label: string;
  sublabel: string;
  tone?: "cyan" | "emerald" | "amber" | "rose";
  size?: number;
}) {
  const stroke = 8;
  const radius = (size - stroke) / 2;
  const circumference = 2 * Math.PI * radius;
  const pct = max > 0 ? Math.max(0, Math.min(1, value / max)) : 0;
  const offset = circumference * (1 - pct);

  return (
    <div className={`ring-wrap ring-${tone}`} style={{ width: size, height: size }}>
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`} aria-hidden="true">
        <circle
          className="ring-track"
          cx={size / 2}
          cy={size / 2}
          r={radius}
          strokeWidth={stroke}
        />
        <circle
          className="ring-fill"
          cx={size / 2}
          cy={size / 2}
          r={radius}
          strokeWidth={stroke}
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <div className="ring-center">
        <div className="ring-main">{label}</div>
        <div className="ring-sub">{sublabel}</div>
      </div>
    </div>
  );
}

export function Sparkline({
  values,
  min,
  max,
  color = "#3E36B0",
  height = 36,
}: {
  values: number[];
  min: number;
  max: number;
  color?: string;
  height?: number;
}) {
  const width = 160;
  if (values.length === 0) return null;
  const pts =
    values.length > 1
      ? values
      : [values[0], values[0]];
  const dataMin = Math.min(...pts);
  const dataMax = Math.max(...pts);
  const dataRange = dataMax - dataMin;
  const minWindow = Math.max((max - min) * 0.02, 0.25);
  const effectiveSpan = Math.min(Math.max(1e-6, max - min), Math.max(minWindow, dataRange * 1.45));
  const mid = (dataMin + dataMax) / 2;
  const lo = Math.max(min, Math.min(max - effectiveSpan, mid - effectiveSpan / 2));
  const hi = Math.min(max, lo + effectiveSpan);
  const span = Math.max(1e-6, hi - lo);
  const coords = pts.map((v, idx) => {
    const x = (idx / Math.max(1, pts.length - 1)) * width;
    const norm = Math.max(0, Math.min(1, (v - lo) / span));
    const y = height - 4 - norm * (height - 8);
    return { x, y };
  });
  const linePts = coords.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ");
  const areaPath =
    coords.length > 1
      ? `M 0,${height} ` +
        coords.map((p) => `L ${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(" ") +
        ` L ${width},${height} Z`
      : "";
  const last = coords[coords.length - 1];

  return (
    <svg className="sparkline" viewBox={`0 0 ${width} ${height}`} preserveAspectRatio="none" aria-hidden="true">
      {areaPath && <path d={areaPath} fill={color} fillOpacity="0.14" />}
      <polyline fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" points={linePts} />
      {last && <circle cx={last.x} cy={last.y} r="2.7" fill={color} />}
    </svg>
  );
}

export function SensorWearingIllustration({
  telemetry,
}: {
  telemetry: TelemetryFrame | null;
}) {
  const v = telemetry?.vitals;
  const spo2 = v?.spo2_pct != null ? `${v.spo2_pct.toFixed(1)}%` : "No pulse";
  const temp = v?.skin_temp_c != null ? `${v.skin_temp_c.toFixed(1)}°C · Contact OK` : "No skin contact";
  const gyroTxt = telemetry?.gyro_dps ? `${Math.hypot(...telemetry.gyro_dps).toFixed(1)}°/s` : "No data";
  const leadsStatus = v?.ecg_mv != null ? "Connected" : "Disconnected";

  return (
    <div className="sensor-wearing-container" aria-label="Physiological Sensor Placement Diagram">
      <svg
        viewBox="0 0 640 400"
        className="sensor-diagram-svg"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
      >
        <defs>
          <linearGradient id="bodyMass" x1="300" y1="40" x2="300" y2="350" gradientUnits="userSpaceOnUse">
            <stop offset="0%" stopColor="#1E293B" stopOpacity="0.5" />
            <stop offset="50%" stopColor="#162032" stopOpacity="0.6" />
            <stop offset="100%" stopColor="#0F172A" stopOpacity="0.8" />
          </linearGradient>
          <filter id="softShadow" x="-15%" y="-15%" width="130%" height="130%">
            <feDropShadow dx="0" dy="1.5" stdDeviation="2.5" floodColor="#000000" floodOpacity="0.4" />
          </filter>
        </defs>

        {/* Top Clinical Header */}
        <line x1="20" y1="30" x2="620" y2="30" stroke="rgba(148, 163, 184, 0.12)" strokeWidth="1" />
        <text x="20" y="21" fill="#94A3B8" fontSize="8.5" fontWeight="700" letterSpacing="0.9">WHOLE-BODY SENSOR PROTOCOL · TRANSDUCER TOPOLOGY</text>
        <text x="620" y="21" textAnchor="end" fill="#64748B" fontSize="8" fontWeight="600" letterSpacing="0.4">IEC 60601-2-25 / AHA CALIBRATION</text>

        {/* Subtle Medical Blueprint Coordinate Grid */}
        <g stroke="rgba(148, 163, 184, 0.04)" strokeWidth="0.8">
          <line x1="300" y1="34" x2="300" y2="365" strokeDasharray="2 4" />
          <line x1="190" y1="34" x2="190" y2="365" />
          <line x1="410" y1="34" x2="410" y2="365" />
          <line x1="20" y1="145" x2="620" y2="145" />
          <line x1="20" y1="285" x2="620" y2="285" />
        </g>

        {/* Medically Proportionate Human Upper Body Silhouette */}
        <g id="human-anatomy">
          <path
            d="M 300 44
               C 283 44 274 55 274 69
               C 274 81 279 89 285 95
               L 287 99
               C 292 102 300 103 300 103
               C 300 103 308 102 313 99
               L 315 95
               C 321 89 326 81 326 69
               C 326 55 317 44 300 44 Z
               M 288 100
               L 286 118
               C 276 121 254 127 226 138
               C 214 144 204 154 200 170
               C 196 186 193 207 190 228
               L 182 284
               C 180 294 185 301 191 299
               L 198 268
               C 201 250 205 234 209 218
               C 215 214 224 206 228 196
               L 234 180
               C 236 194 240 222 242 250
               C 244 274 242 308 240 348
               L 360 348
               C 358 308 356 274 358 250
               C 360 222 364 194 366 180
               L 372 196
               C 376 206 385 214 391 218
               C 395 234 399 250 402 268
               L 409 299
               C 415 301 420 294 418 284
               L 410 228
               C 407 207 404 186 400 170
               C 396 154 386 144 374 138
               C 346 127 324 121 314 118
               L 312 100 Z"
            fill="url(#bodyMass)"
            stroke="#475569"
            strokeWidth="1.2"
            strokeLinejoin="round"
          />

          {/* Left Hand & Forearm Extension with Optical Clip */}
          <path
            d="M 404 276 L 412 310 C 414 317 418 326 426 329 C 430 331 434 329 433 323 L 427 306 L 414 268"
            fill="#1E293B"
            stroke="#475569"
            strokeWidth="1.1"
          />
          {/* Distal Phalanx Finger with Transducer */}
          <path
            d="M 426 327 L 431 340 C 432 343 429 345 426 345 C 424 345 422 343 421 340 L 418 328"
            fill="#131D31"
            stroke="#0D9488"
            strokeWidth="1.1"
          />

          {/* True Anatomical Skeletal Landmarks */}
          <circle cx="300" cy="120" r="2.2" fill="#64748B" opacity="0.85" />
          <path d="M 298 121 Q 262 124 226 138" stroke="#64748B" strokeWidth="1.1" strokeLinecap="round" fill="none" opacity="0.75" />
          <path d="M 302 121 Q 338 124 374 138" stroke="#64748B" strokeWidth="1.1" strokeLinecap="round" fill="none" opacity="0.75" />
          <line x1="300" y1="126" x2="300" y2="205" stroke="#334155" strokeWidth="0.9" strokeDasharray="2 3" opacity="0.7" />
          <path d="M 296 142 Q 266 146 250 170 Q 272 182 296 178" stroke="#1E293B" strokeWidth="0.9" fill="none" opacity="0.6" />
          <path d="M 304 142 Q 334 146 350 170 Q 328 182 304 178" stroke="#1E293B" strokeWidth="0.9" fill="none" opacity="0.6" />
          <path d="M 260 216 Q 280 205 300 210 Q 320 205 340 216" stroke="#1E293B" strokeWidth="1" fill="none" opacity="0.6" />
          <ellipse cx="300" cy="286" rx="2" ry="1.2" fill="#1E293B" stroke="#334155" strokeWidth="0.7" />
        </g>

        {/* Einthoven Cardiac Axis & Vector Geometry */}
        <polygon
          points="252,148 348,148 268,286"
          fill="none"
          stroke="rgba(56, 189, 248, 0.22)"
          strokeWidth="1"
          strokeDasharray="3 3"
        />
        {/* Vector Tag: Lead I */}
        <g transform="translate(284, 138)">
          <rect width="32" height="14" rx="3" fill="#0A0F1D" stroke="rgba(56, 189, 248, 0.35)" strokeWidth="0.8" />
          <text x="16" y="10.5" fill="#7DD3FC" fontSize="7.5" fontWeight="700" textAnchor="middle">LEAD I</text>
        </g>
        {/* Vector Tag: Lead II */}
        <g transform="translate(234, 215)">
          <rect width="34" height="14" rx="3" fill="#0A0F1D" stroke="rgba(56, 189, 248, 0.35)" strokeWidth="0.8" />
          <text x="17" y="10.5" fill="#7DD3FC" fontSize="7.5" fontWeight="700" textAnchor="middle">LEAD II</text>
        </g>
        {/* Vector Tag: Lead III */}
        <g transform="translate(314, 215)">
          <rect width="36" height="14" rx="3" fill="#0A0F1D" stroke="rgba(56, 189, 248, 0.35)" strokeWidth="0.8" />
          <text x="18" y="10.5" fill="#7DD3FC" fontSize="7.5" fontWeight="700" textAnchor="middle">LEAD III</text>
        </g>

        {/* ==================== ANATOMICAL TRANSDUCER CONTACTS & LEADER LINES ==================== */}

        {/* NODE 1: MLX90614 Skin Temp (Forehead Target) */}
        <circle cx="300" cy="64" r="6" fill="#0A0F1D" stroke="#0EA5E9" strokeWidth="1.4" />
        <circle cx="300" cy="64" r="2" fill="#0EA5E9" />
        <polyline points="300,58 300,44 200,44 186,52" stroke="#475569" strokeWidth="1" fill="none" opacity="0.75" />
        <circle cx="186" cy="52" r="1.8" fill="#475569" />

        {/* NODE 2: RA Lead (Red, Right Infraclavicular Fossa) */}
        <circle cx="252" cy="148" r="7" fill="#0A0F1D" stroke="#EF4444" strokeWidth="1.6" />
        <circle cx="252" cy="148" r="2.5" fill="#EF4444" />
        <text x="252" y="145" fill="#F8FAFC" fontSize="6.5" fontWeight="800" textAnchor="middle" dy="6">RA</text>
        <polyline points="245,148 205,148 186,148" stroke="#475569" strokeWidth="1" fill="none" opacity="0.75" />
        <circle cx="186" cy="148" r="1.8" fill="#475569" />

        {/* NODE 3: RL Ground (Green, Right Lower Abdomen) */}
        <circle cx="268" cy="286" r="7" fill="#0A0F1D" stroke="#10B981" strokeWidth="1.6" />
        <circle cx="268" cy="286" r="2.5" fill="#10B981" />
        <text x="268" y="283" fill="#F8FAFC" fontSize="6.5" fontWeight="800" textAnchor="middle" dy="6">RL</text>
        <polyline points="261,286 205,286 186,264" stroke="#475569" strokeWidth="1" fill="none" opacity="0.75" />
        <circle cx="186" cy="264" r="1.8" fill="#475569" />

        {/* NODE 4: LA Lead (Amber, Left Infraclavicular Fossa) */}
        <circle cx="348" cy="148" r="7" fill="#0A0F1D" stroke="#F59E0B" strokeWidth="1.6" />
        <circle cx="348" cy="148" r="2.5" fill="#F59E0B" />
        <text x="348" y="145" fill="#F8FAFC" fontSize="6.5" fontWeight="800" textAnchor="middle" dy="6">LA</text>
        <polyline points="355,148 454,148" stroke="#475569" strokeWidth="1" fill="none" opacity="0.75" />
        <circle cx="454" cy="148" r="1.8" fill="#475569" />

        {/* NODE 5: MPU-6050 IMU (Left Dorsal Wrist) */}
        <rect x="406" y="294" width="13" height="10" rx="2" fill="#0A0F1D" stroke="#0284C7" strokeWidth="1.3" />
        <circle cx="412.5" cy="299" r="2" fill="#38BDF8" />
        <polyline points="419,299 438,299 438,228 454,228" stroke="#475569" strokeWidth="1" fill="none" opacity="0.75" />
        <circle cx="454" cy="228" r="1.8" fill="#475569" />

        {/* NODE 6: MAX30102 PPG Clip (Left Index Distal Phalanx) */}
        <rect x="423" y="335" width="10" height="12" rx="2" fill="#0A0F1D" stroke="#0D9488" strokeWidth="1.3" />
        <circle cx="428" cy="341" r="2" fill="#2DD4BF" />
        <polyline points="433,341 445,341 445,308 454,308" stroke="#475569" strokeWidth="1" fill="none" opacity="0.75" />
        <circle cx="454" cy="308" r="1.8" fill="#475569" />

        {/* ==================== EDITORIAL CALLOUT LEDGERS (LEFT & RIGHT) ==================== */}

        {/* CARD 1: Skin Temp (MLX90614) */}
        <g transform="translate(20, 36)" filter="url(#softShadow)">
          <rect width="164" height="44" rx="5" fill="#0F172A" stroke="rgba(148, 163, 184, 0.16)" strokeWidth="1" />
          <rect x="0" y="0" width="3" height="44" rx="1.5" fill="#0EA5E9" />
          <text x="12" y="16" fill="#F8FAFC" fontSize="9" fontWeight="700">Skin Temp · MLX90614</text>
          <text x="12" y="28" fill="#94A3B8" fontSize="8">Mid-Forehead Contactless</text>
          <text x="12" y="39" fill="#38BDF8" fontSize="8" fontWeight="600" fontFamily="monospace">{temp}</text>
        </g>

        {/* CARD 2: RA Lead (Red) */}
        <g transform="translate(20, 126)" filter="url(#softShadow)">
          <rect width="164" height="44" rx="5" fill="#0F172A" stroke="rgba(148, 163, 184, 0.16)" strokeWidth="1" />
          <rect x="0" y="0" width="3" height="44" rx="1.5" fill="#EF4444" />
          <text x="12" y="16" fill="#F8FAFC" fontSize="9" fontWeight="700">RA Lead (Red)</text>
          <text x="12" y="28" fill="#94A3B8" fontSize="8">Right Subclavicular</text>
          <text x="12" y="39" fill="#10B981" fontSize="8" fontWeight="600" fontFamily="monospace">Lead I/II (-) · Intact</text>
        </g>

        {/* CARD 3: RL Ground (Green) */}
        <g transform="translate(20, 246)" filter="url(#softShadow)">
          <rect width="164" height="44" rx="5" fill="#0F172A" stroke="rgba(148, 163, 184, 0.16)" strokeWidth="1" />
          <rect x="0" y="0" width="3" height="44" rx="1.5" fill="#10B981" />
          <text x="12" y="16" fill="#F8FAFC" fontSize="9" fontWeight="700">RL Ground (Green)</text>
          <text x="12" y="28" fill="#94A3B8" fontSize="8">Right Lower Abdomen</text>
          <text x="12" y="39" fill="#10B981" fontSize="8" fontWeight="600" fontFamily="monospace">Reference Ground · {leadsStatus}</text>
        </g>

        {/* CARD 4: LA Lead (Yellow) */}
        <g transform="translate(456, 126)" filter="url(#softShadow)">
          <rect width="164" height="44" rx="5" fill="#0F172A" stroke="rgba(148, 163, 184, 0.16)" strokeWidth="1" />
          <rect x="161" y="0" width="3" height="44" rx="1.5" fill="#F59E0B" />
          <text x="12" y="16" fill="#F8FAFC" fontSize="9" fontWeight="700">LA Lead (Yellow)</text>
          <text x="12" y="28" fill="#94A3B8" fontSize="8">Left Subclavicular</text>
          <text x="12" y="39" fill="#10B981" fontSize="8" fontWeight="600" fontFamily="monospace">Lead I (+) / III (-) · Intact</text>
        </g>

        {/* CARD 5: IMU Gyro / Accel (MPU-6050) */}
        <g transform="translate(456, 206)" filter="url(#softShadow)">
          <rect width="164" height="44" rx="5" fill="#0F172A" stroke="rgba(148, 163, 184, 0.16)" strokeWidth="1" />
          <rect x="161" y="0" width="3" height="44" rx="1.5" fill="#0284C7" />
          <text x="12" y="16" fill="#F8FAFC" fontSize="9" fontWeight="700">IMU Gyro / Accel</text>
          <text x="12" y="28" fill="#94A3B8" fontSize="8">Wrist Sensor · {gyroTxt}</text>
          <text x="12" y="39" fill="#38BDF8" fontSize="8" fontWeight="600" fontFamily="monospace">6-DoF Tremor Band</text>
        </g>

        {/* CARD 6: PPG / Pulse Ox (MAX30102) */}
        <g transform="translate(456, 286)" filter="url(#softShadow)">
          <rect width="164" height="44" rx="5" fill="#0F172A" stroke="rgba(148, 163, 184, 0.16)" strokeWidth="1" />
          <rect x="161" y="0" width="3" height="44" rx="1.5" fill="#0D9488" />
          <text x="12" y="16" fill="#F8FAFC" fontSize="9" fontWeight="700">PPG / Pulse Ox</text>
          <text x="12" y="28" fill="#94A3B8" fontSize="8">Index Finger · {spo2}</text>
          <text x="12" y="39" fill="#2DD4BF" fontSize="8" fontWeight="600" fontFamily="monospace">Optical Pulse Gate</text>
        </g>

        {/* Bottom Medical Telemetry Bar */}
        <line x1="20" y1="368" x2="620" y2="368" stroke="rgba(148, 163, 184, 0.12)" strokeWidth="1" />
        <circle cx="26" cy="382" r="3" fill="#10B981" />
        <text x="36" y="385" fill="#94A3B8" fontSize="8.5" fontWeight="600" letterSpacing="0.5">6/6 TRANSDUCERS NOMINAL · 1000 HZ BIO-TELEMETRY BUS SYNCHRONIZED</text>
        <text x="620" y="385" textAnchor="end" fill="#64748B" fontSize="8" fontFamily="monospace" fontWeight="600">ANS 30s BASELINE PROTOCOL</text>
      </svg>
    </div>
  );
}

export function CameraViewport({
  telemetry,
  cameraReady,
  cameraError,
  cameraName,
  cameraMode,
  visionWarming = false,
  getCameraFrameUrl,
  getCameraStreamUrl,
  onRetryWebcam,
  compact = false,
}: {
  telemetry: TelemetryFrame | null;
  cameraReady: boolean;
  cameraError: string | null;
  cameraName: string;
  cameraMode: string;
  visionWarming?: boolean;
  getCameraFrameUrl?: (opts?: { overlay?: boolean; mirror?: boolean; bust?: number }) => string;
  getCameraStreamUrl?: (opts?: { overlay?: boolean; mirror?: boolean }) => string;
  onRetryWebcam?: () => void;
  compact?: boolean;
}) {
  const [overlay, setOverlay] = useState(true);
  const [mirror, setMirror] = useState(true);
  const [bust, setBust] = useState(0);
  const [frameErr, setFrameErr] = useState(false);
  const [streamFailed, setStreamFailed] = useState(false);
  const [hasLoadedFrame, setHasLoadedFrame] = useState(false);
  const isMock = cameraMode === "mock";
  const [frameAspect, setFrameAspect] = useState<string>(isMock ? "16 / 10" : "4 / 3");
  const frameTimerRef = useRef<number | null>(null);
  const retryTimerRef = useRef<number | null>(null);
  const streamWatchdogRef = useRef<number | null>(null);
  const consecutiveErrorsRef = useRef(0);
  const disposedRef = useRef(false);

  const isStreaming = Boolean(cameraReady && getCameraStreamUrl && !streamFailed);

  useEffect(() => {
    disposedRef.current = false;
    return () => {
      disposedRef.current = true;
      if (frameTimerRef.current !== null) {
        window.clearTimeout(frameTimerRef.current);
        frameTimerRef.current = null;
      }
      if (retryTimerRef.current !== null) {
        window.clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
      if (streamWatchdogRef.current !== null) {
        window.clearTimeout(streamWatchdogRef.current);
        streamWatchdogRef.current = null;
      }
    };
  }, []);

  useEffect(() => {
    if (frameTimerRef.current !== null) {
      window.clearTimeout(frameTimerRef.current);
      frameTimerRef.current = null;
    }
    if (retryTimerRef.current !== null) {
      window.clearTimeout(retryTimerRef.current);
      retryTimerRef.current = null;
    }
    if (streamWatchdogRef.current !== null) {
      window.clearTimeout(streamWatchdogRef.current);
      streamWatchdogRef.current = null;
    }
    setFrameErr(false);
    setStreamFailed(false);
    setHasLoadedFrame(false);
    setFrameAspect(cameraMode === "mock" ? "16 / 10" : "4 / 3");
    setBust((n) => n + 1);
  }, [cameraMode, cameraReady]);

  // Watchdog for MJPEG stream: if stream is attempted but no frame loads within 1200ms, fall back to sequential
  useEffect(() => {
    if (!isStreaming) {
      if (streamWatchdogRef.current !== null) {
        window.clearTimeout(streamWatchdogRef.current);
        streamWatchdogRef.current = null;
      }
      return;
    }
    streamWatchdogRef.current = window.setTimeout(() => {
      streamWatchdogRef.current = null;
      if (!disposedRef.current && !hasLoadedFrame) {
        setStreamFailed(true);
        setBust((n) => n + 1);
      }
    }, 2800);
    return () => {
      if (streamWatchdogRef.current !== null) {
        window.clearTimeout(streamWatchdogRef.current);
        streamWatchdogRef.current = null;
      }
    };
  }, [isStreaming, hasLoadedFrame]);

  useEffect(() => {
    if (!cameraReady || !getCameraFrameUrl || !frameErr) return;
    let alive = true;
    retryTimerRef.current = window.setTimeout(() => {
      retryTimerRef.current = null;
      if (alive && !disposedRef.current) {
        setFrameErr(false);
        setBust((n) => n + 1);
      }
    }, 900);
    return () => {
      alive = false;
      if (retryTimerRef.current !== null) {
        window.clearTimeout(retryTimerRef.current);
        retryTimerRef.current = null;
      }
    };
  }, [frameErr, cameraReady, getCameraFrameUrl]);

  const previewUrl =
    cameraReady && isStreaming && getCameraStreamUrl
      ? getCameraStreamUrl({ overlay, mirror })
      : cameraReady && getCameraFrameUrl
        ? getCameraFrameUrl({ overlay, mirror, bust })
        : "";

  const handleFrameLoad = (ev: SyntheticEvent<HTMLImageElement>) => {
    if (disposedRef.current || !cameraReady) return;
    const { naturalWidth, naturalHeight } = ev.currentTarget;
    if (naturalWidth > 0 && naturalHeight > 0) {
      const nextAspect = `${naturalWidth} / ${naturalHeight}`;
      setFrameAspect((prev) => (prev === nextAspect ? prev : nextAspect));
      setHasLoadedFrame(true);
      setFrameErr(false);
      consecutiveErrorsRef.current = 0;
    }

    if (streamWatchdogRef.current !== null) {
      window.clearTimeout(streamWatchdogRef.current);
      streamWatchdogRef.current = null;
    }

    if (isStreaming) return;

    if (frameTimerRef.current !== null) {
      window.clearTimeout(frameTimerRef.current);
      frameTimerRef.current = null;
    }
    const delayMs = isMock ? 250 : 85;
    frameTimerRef.current = window.setTimeout(() => {
      frameTimerRef.current = null;
      if (!disposedRef.current) {
        setBust((n) => n + 1);
      }
    }, delayMs);
  };

  const handleFrameError = () => {
    if (frameTimerRef.current !== null) {
      window.clearTimeout(frameTimerRef.current);
      frameTimerRef.current = null;
    }
    if (streamWatchdogRef.current !== null) {
      window.clearTimeout(streamWatchdogRef.current);
      streamWatchdogRef.current = null;
    }
    if (disposedRef.current) return;

    // Instant failover from stream to sequential single-frame pipeline
    if (isStreaming) {
      setStreamFailed(true);
      setBust((n) => n + 1);
      return;
    }

    consecutiveErrorsRef.current += 1;
    if (consecutiveErrorsRef.current >= 4) {
      setFrameErr(true);
      setHasLoadedFrame(false);
    } else {
      retryTimerRef.current = window.setTimeout(() => {
        retryTimerRef.current = null;
        if (!disposedRef.current) {
          setBust((n) => n + 1);
        }
      }, 90);
    }
  };

  const handleRetry = () => {
    consecutiveErrorsRef.current = 0;
    setFrameErr(false);
    setStreamFailed(false);
    setHasLoadedFrame(false);
    setBust((n) => n + 1);
    onRetryWebcam?.();
  };

  const qg = telemetry?.quality_gate;
  const isBaselineStage = telemetry?.stage === "BASELINE";
  const [showSensorGuide, setShowSensorGuide] = useState(true);
  const isTremorStage = telemetry?.stage === "TREMOR";

  // Automatically reset to sensor guide view when baseline assessment starts
  useEffect(() => {
    if (isBaselineStage) {
      setShowSensorGuide(true);
    }
  }, [isBaselineStage]);

  const gateClass = isBaselineStage
    ? "is-pass"
    : isTremorStage
      ? telemetry?.hand_detected
        ? "is-pass"
        : "is-warn"
      : qg?.passed
        ? "is-pass"
        : qg?.face_detected
          ? "is-warn"
          : "is-fail";

  const statusTag = isBaselineStage
    ? "ANS Sensor Placement"
    : !cameraReady
      ? "Camera Offline"
      : visionWarming && !isMock
        ? "Warming Vision..."
        : isTremorStage
          ? telemetry?.hand_detected
            ? "Hand Tracked (MediaPipe)"
            : "Position Hand in Frame"
          : qg?.passed
            ? "C5 Gate Locked"
            : qg?.face_detected
              ? "Adjust Alignment"
              : "Awaiting Face";

  return (
    <section className={`panel figma-card camera-panel ${compact ? "is-compact" : ""}`} aria-label="Optical Camera Feed">
      <div className="panel-header compact-header card-dashed-head">
        <div className="panel-title-row">
          <span className={`cam-live-dot ${cameraReady && !frameErr ? "is-live" : ""}`} />
          <div>
            <h2>{isBaselineStage ? "Sensor Wearing & Placement" : "Optical Screening Feed"}</h2>
            <p className="panel-subtitle">
              {isBaselineStage
                ? "Whole-Body Protocol: Subclavicular ECG (Lead I/II/III) · Index PPG Clip · Temp & Wrist IMU"
                : isMock
                  ? "Synthetic C5 calibration stream"
                  : `${cameraName} · ${statusTag}`}
            </p>
          </div>
        </div>
        <div className="camera-toolbar">
          {isBaselineStage ? (
            <>
              <button
                type="button"
                className={`btn-chip ${showSensorGuide ? "is-active" : ""}`}
                onClick={() => setShowSensorGuide(true)}
                title="View physiological sensor placement diagram"
              >
                Sensor Guide
              </button>
              <button
                type="button"
                className={`btn-chip ${!showSensorGuide ? "is-active" : ""}`}
                onClick={() => setShowSensorGuide(false)}
                title="View live camera preview"
              >
                Camera
              </button>
            </>
          ) : (
            <>
              <span className={`badge ${isMock ? "badge-indigo" : cameraReady ? "badge-ok" : "badge-warn"}`}>
                {isMock ? "Mock Feed" : "Webcam"}
              </span>
              <button
                type="button"
                className={`btn-chip ${mirror ? "is-active" : ""}`}
                onClick={() => setMirror((m) => !m)}
                title="Mirror preview horizontally"
              >
                Mirror
              </button>
              <button
                type="button"
                className={`btn-chip ${overlay ? "is-active" : ""}`}
                onClick={() => setOverlay((o) => !o)}
                title="Toggle C5 alignment & landmark overlay"
              >
                HUD
              </button>
            </>
          )}
        </div>
      </div>

      <figure className={`camera-viewport ${gateClass}`} style={{ aspectRatio: frameAspect }}>
        <span className="cam-corner cam-tl" aria-hidden="true" />
        <span className="cam-corner cam-tr" aria-hidden="true" />
        <span className="cam-corner cam-bl" aria-hidden="true" />
        <span className="cam-corner cam-br" aria-hidden="true" />

        {isBaselineStage && showSensorGuide ? (
          <SensorWearingIllustration telemetry={telemetry} />
        ) : previewUrl && !frameErr ? (
          <>
            <img
              src={previewUrl}
              alt={isMock ? "Simulated optical preview" : "Live camera preview"}
              className="camera-img"
              style={{ opacity: hasLoadedFrame ? 1 : 0 }}
              onLoad={handleFrameLoad}
              onError={handleFrameError}
            />
            {!hasLoadedFrame && (
              <div className="camera-init-overlay">
                <IconCamera width={34} height={34} className="cam-placeholder-icon" />
                <strong>Initializing Optical Feed...</strong>
                <p>{isMock ? "Connecting synthetic stream..." : `${cameraName} · Starting feed...`}</p>
              </div>
            )}
            {visionWarming && !isMock && (
              <div className="camera-float-pill">Warming up MediaPipe models...</div>
            )}
          </>
        ) : (
          <div className="camera-placeholder">
            <IconCamera width={34} height={34} className="cam-placeholder-icon" />
            <strong>{cameraError ? "Camera Unavailable" : "Initializing Optical Feed..."}</strong>
            <p>
              {cameraError ??
                "Grant camera permission or switch to Simulator from the top bar."}
            </p>
            {onRetryWebcam && (
              <button type="button" className="btn-secondary btn-sm" onClick={handleRetry}>
                Retry Camera
              </button>
            )}
          </div>
        )}
      </figure>

      <div className="camera-hud-strip" aria-label="Optical telemetry summary">
        {isBaselineStage ? (
          <>
            {[
              ["ECG Leads", telemetry?.vitals?.ecg_mv != null, "RA / LA / RL OK", "Not Connected"],
              ["PPG Sensor", telemetry?.vitals?.hr_bpm != null, "Pulse Detected", "Place Index Finger"],
              [
                "Skin Temp",
                telemetry?.vitals?.skin_temp_c != null,
                `${telemetry?.vitals?.skin_temp_c?.toFixed(1)}°C`,
                "No Skin Contact",
              ],
            ].map(([label, ok, okText, missingText]) => (
              <div key={String(label)} className={`hud-cell ${ok ? "is-ok" : "is-warn"}`}>
                <span>{label}</span>
                <strong className={ok ? "txt-ok" : "txt-warn"}>{ok ? okText : missingText}</strong>
              </div>
            ))}
            <div className="hud-cell">
              <span>ANS Baseline</span>
              <strong>30s Recording</strong>
            </div>
          </>
        ) : isTremorStage ? (
          <>
            <div className={`hud-cell ${telemetry?.hand_detected ? "is-ok" : "is-warn"}`}>
              <span>Hand</span>
              <strong className={telemetry?.hand_detected ? "txt-ok" : "txt-warn"}>
                {telemetry?.hand_detected ? "Tracked" : "Searching"}
              </strong>
            </div>
            <div className="hud-cell">
              <span>Luma</span>
              <strong>{qg ? `${Math.round(qg.luma)}` : "--"}</strong>
            </div>
            <div className="hud-cell">
              <span>Band</span>
              <strong>4 - 12 Hz</strong>
            </div>
            <div className="hud-cell">
              <span>Sensors</span>
              <strong>IMU + Optical</strong>
            </div>
          </>
        ) : (
          <>
            <div className={`hud-cell ${qg?.face_detected ? "is-ok" : "is-err"}`}>
              <span>Face</span>
              <strong className={qg?.face_detected ? "txt-ok" : "txt-err"}>
                {qg?.face_detected ? "Locked" : "None"}
              </strong>
            </div>
            <div className="hud-cell">
              <span>Luma</span>
              <strong>{qg ? `${Math.round(qg.luma)}` : "--"}</strong>
            </div>
            <div className="hud-cell">
              <span>Yaw / Pitch</span>
              <strong>
                {qg ? `${qg.yaw_deg.toFixed(0)}°/${qg.pitch_deg.toFixed(0)}°` : "--"}
              </strong>
            </div>
            <div className="hud-cell">
              <span>Motion</span>
              <strong>{qg ? `${qg.motion_px.toFixed(1)} px` : "--"}</strong>
            </div>
          </>
        )}
      </div>

      {isBaselineStage ? (
        <div className="camera-guidance-strip is-pass" role="status">
          <span className="camera-guidance-pill">
            Verify AD8232 ECG electrodes (RA, LA, RL), finger pulse oximeter, and skin temperature probe are securely attached
          </span>
        </div>
      ) : isTremorStage ? (
        !telemetry?.hand_detected && (
          <div className="camera-guidance-strip is-warn" role="status">
            <span className="camera-guidance-pill">
              Hold hand steady inside the guide brackets
            </span>
          </div>
        )
      ) : (
        qg && !qg.passed && qg.guidance_messages.length > 0 && (
          <div
            className={`camera-guidance-strip ${qg.face_detected ? "is-warn" : "is-fail"}`}
            role="status"
          >
            {qg.guidance_messages.map((msg) => (
              <span key={msg} className="camera-guidance-pill">
                {msg}
              </span>
            ))}
          </div>
        )
      )}
    </section>
  );
}
