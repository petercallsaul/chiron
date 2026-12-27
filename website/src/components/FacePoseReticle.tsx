interface FacePoseReticleProps {
  perclosPct: number;
  ear: number;
  yawnCount: number;
  headPitchDeg: number;
  chinNoseRatio: number;
  luma: number;
  motionPx: number;
  qualityPassed: boolean;
}

export function FacePoseReticle({
  perclosPct,
  ear,
  yawnCount,
  headPitchDeg,
  chinNoseRatio,
  luma,
  motionPx,
  qualityPassed
}: FacePoseReticleProps) {
  const eyeOpen = Math.max(1.2, Math.min(7.5, (ear / 0.32) * 7.2 * (1 - perclosPct / 95)));
  const mouthOpen = Math.max(1.5, Math.min(11, 1.5 + yawnCount * 1.9));
  const pitchShift = Math.min(16, headPitchDeg * 0.55);
  const brightness = Math.max(0.28, Math.min(1.1, luma / 145));
  const tone = !qualityPassed ? "fail" : perclosPct >= 30 || yawnCount >= 4 ? "fail" : perclosPct >= 15 || headPitchDeg >= 18 ? "warn" : "ok";
  const accent = tone === "fail" ? "#F43F5E" : tone === "warn" ? "#F59E0B" : "#14B8A6";

  return (
    <div className="scope-card">
      <div className="scope-head">
        <span className="scope-label">
          <span className={`live-dot tone-${tone}`} />
          C1–C5 Optical Reticle
        </span>
        <span className="scope-meta mono">
          {qualityPassed ? `luma ${luma.toFixed(0)} · motion ${motionPx.toFixed(1)}px` : "GATE BLOCKED"}
        </span>
      </div>
      <div className="reticle-wrap" style={{ filter: `brightness(${brightness})` }}>
        <div className="reticle-3d-stage">
          <div
            className="reticle-3d-plane"
            style={{
              transform: `rotateX(${Math.min(26, headPitchDeg * 1.1)}deg) rotateY(${Math.sin(perclosPct * 0.1) * 10}deg)`
            }}
          >
            <svg
              viewBox="0 0 240 118"
              width="100%"
              height="100%"
              role="img"
              aria-label={`Facial alertness reticle showing PERCLOS ${perclosPct}%, head pitch ${headPitchDeg} degrees`}
            >
              {/* Corner HUD ticks */}
              <path d="M16 26V14h12M224 26V14h-12M16 92v12h12M224 92v12h-12" fill="none" stroke={accent} strokeWidth="1.2" opacity="0.65" />
              {/* Head mesh wireframe */}
              <g transform={`translate(0, ${pitchShift * 0.45})`}>
                <ellipse
                  cx="120"
                  cy="56"
                  rx="34"
                  ry={40 * Math.max(0.84, chinNoseRatio)}
                  fill="rgba(255,255,255,0.02)"
                  stroke="rgba(255,255,255,0.35)"
                  strokeWidth="1.1"
                />
                {/* Crosshair guides */}
                <line x1="120" y1="22" x2="120" y2="90" stroke="rgba(255,255,255,0.08)" strokeDasharray="2 3" />
                <line x1="88" y1="46" x2="152" y2="46" stroke="rgba(255,255,255,0.08)" strokeDasharray="2 3" />
                {/* Eyes (C1 EAR / PERCLOS) */}
                <ellipse cx="105" cy="46" rx="8.5" ry={eyeOpen} fill="none" stroke={accent} strokeWidth="1.5" />
                <ellipse cx="135" cy="46" rx="8.5" ry={eyeOpen} fill="none" stroke={accent} strokeWidth="1.5" />
                {/* Nose bridge (C3) */}
                <path d="M120 46 L117 62 L123 62 Z" fill="none" stroke="rgba(255,255,255,0.35)" strokeWidth="1" />
                {/* Mouth (C2 MAR / Yawns) */}
                <ellipse cx="120" cy="75" rx={mouthOpen > 4 ? 10 : 12} ry={mouthOpen} fill="none" stroke={yawnCount >= 2 ? "#F59E0B" : "rgba(255,255,255,0.5)"} strokeWidth="1.3" />
              </g>
              {/* Side telemetry annotations */}
              <text x="20" y="54" fontSize="8.5" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">
                EAR {ear.toFixed(2)}
              </text>
              <text x="20" y="68" fontSize="8.5" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">
                PERC {perclosPct.toFixed(0)}%
              </text>
              <text x="172" y="54" fontSize="8.5" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">
                PITCH {headPitchDeg.toFixed(0)}d
              </text>
              <text x="172" y="68" fontSize="8.5" fill="#94A3B8" fontFamily="JetBrains Mono, monospace">
                YAWNS {yawnCount}
              </text>
            </svg>
          </div>
        </div>
      </div>
    </div>
  );
}
