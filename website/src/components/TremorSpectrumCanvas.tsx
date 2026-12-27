import { useMemo } from "react";

interface TremorSpectrumCanvasProps {
  gyroBandPower: number;
  cameraBandEnergy: number;
  dominantFreqHz: number;
}

export function TremorSpectrumCanvas({
  gyroBandPower,
  cameraBandEnergy,
  dominantFreqHz
}: TremorSpectrumCanvasProps) {
  const bins = useMemo(() => {
    // 28 frequency bins spanning 1 Hz to 14.5 Hz (0.5 Hz spacing)
    return Array.from({ length: 28 }, (_, idx) => {
      const hz = 1 + idx * 0.5;
      const inBand = hz >= 4 && hz <= 12;
      const dist = Math.abs(hz - dominantFreqHz);
      const peakGyro = Math.exp(-Math.pow(dist / 0.85, 2)) * gyroBandPower;
      const peakCam = Math.exp(-Math.pow((hz - (dominantFreqHz + 0.15)) / 1.0, 2)) * cameraBandEnergy;
      const floor = inBand ? 0.012 + 0.006 * Math.sin(idx * 1.9) : 0.007;
      return {
        hz,
        inBand,
        gyro: Math.min(0.4, floor + peakGyro),
        cam: Math.min(0.4, floor + peakCam)
      };
    });
  }, [gyroBandPower, cameraBandEnergy, dominantFreqHz]);

  const maxScale = 0.4;
  const delta = Math.abs(gyroBandPower - cameraBandEnergy);
  const statusTone =
    delta > 0.12
      ? "warn"
      : gyroBandPower >= 0.2 || cameraBandEnergy >= 0.2
        ? "fail"
        : gyroBandPower >= 0.08 || cameraBandEnergy >= 0.08
          ? "warn"
          : "ok";

  const unfitY = 100 - (0.2 / maxScale) * 100;
  const cautionY = 100 - (0.08 / maxScale) * 100;

  return (
    <div className="scope-card">
      <div className="scope-head">
        <span className="scope-label">
          <span className={`live-dot tone-${statusTone}`} />
          MPU6050 4–12 Hz FFT
        </span>
        <span className="scope-meta mono">
          peak {dominantFreqHz.toFixed(1)} Hz · gyro {gyroBandPower.toFixed(2)} · cam {cameraBandEnergy.toFixed(2)}
        </span>
      </div>
      <div className="fft-wrap">
        <svg
          viewBox="0 0 360 118"
          width="100%"
          height="100%"
          preserveAspectRatio="none"
          role="img"
          aria-label={`Hand tremor frequency spectrum peaking at ${dominantFreqHz} Hz with power ${gyroBandPower}`}
        >
          {/* 4-12 Hz diagnostic band highlight */}
          <rect x={(3 / 14) * 360} y="0" width={(8 / 14) * 360} height="100" fill="rgba(20, 184, 166, 0.05)" />
          {/* Threshold lines */}
          <line x1="0" y1={unfitY} x2="360" y2={unfitY} stroke="rgba(244, 63, 94, 0.55)" strokeDasharray="4 4" strokeWidth="1" />
          <line x1="0" y1={cautionY} x2="360" y2={cautionY} stroke="rgba(245, 158, 11, 0.45)" strokeDasharray="4 4" strokeWidth="1" />
          {bins.map((b, i) => {
            const x = i * (360 / bins.length) + 2;
            const bw = 360 / bins.length - 4;
            const gh = (b.gyro / maxScale) * 96;
            const ch = (b.cam / maxScale) * 96;
            const barColor =
              !b.inBand
                ? "rgba(255,255,255,0.16)"
                : b.gyro >= 0.2
                  ? "#F43F5E"
                  : b.gyro >= 0.08
                    ? "#F59E0B"
                    : "#14B8A6";
            return (
              <g key={b.hz}>
                <rect x={x} y={100 - gh} width={bw} height={gh} rx="1.5" fill={barColor} opacity="0.92" />
                <rect x={x + bw * 0.25} y={100 - ch} width={bw * 0.5} height={ch} rx="1" fill="#FFFFFF" opacity="0.28" />
              </g>
            );
          })}
          {/* X axis labels */}
          <text x="6" y="114" fontSize="9" fill="#64748B" fontFamily="JetBrains Mono, monospace">1 Hz</text>
          <text x="90" y="114" fontSize="9" fill="#14B8A6" fontFamily="JetBrains Mono, monospace">4 Hz</text>
          <text x="274" y="114" fontSize="9" fill="#14B8A6" fontFamily="JetBrains Mono, monospace">12 Hz</text>
          <text x="326" y="114" fontSize="9" fill="#64748B" fontFamily="JetBrains Mono, monospace">14 Hz</text>
        </svg>
      </div>
    </div>
  );
}
