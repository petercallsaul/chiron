import { useId } from "react";
import { Minus, Plus } from "lucide-react";

interface MetricControlProps {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  hint?: string;
  onChange: (next: number) => void;
}

function clampStep(val: number, min: number, max: number, step: number): number {
  const clamped = Math.max(min, Math.min(max, val));
  const decimals = (step.toString().split(".")[1] ?? "").length;
  return Number(clamped.toFixed(decimals));
}

export function MetricControl({
  label,
  value,
  min,
  max,
  step,
  unit,
  hint,
  onChange
}: MetricControlProps) {
  const id = useId();
  const decimals = (step.toString().split(".")[1] ?? "").length;
  const pct = ((value - min) / (max - min)) * 100;

  return (
    <div className="metric-control">
      <div className="metric-control-head">
        <label htmlFor={id} className="metric-control-label">
          {label}
        </label>
        <div className="metric-nudge-group">
          <button
            type="button"
            className="nudge-btn"
            aria-label={`Decrease ${label}`}
            onClick={() => onChange(clampStep(value - step, min, max, step))}
          >
            <Minus size={12} strokeWidth={2} aria-hidden="true" />
          </button>
          <span className="metric-control-val">
            {value.toFixed(decimals)} {unit}
          </span>
          <button
            type="button"
            className="nudge-btn"
            aria-label={`Increase ${label}`}
            onClick={() => onChange(clampStep(value + step, min, max, step))}
          >
            <Plus size={12} strokeWidth={2} aria-hidden="true" />
          </button>
        </div>
      </div>
      <input
        id={id}
        type="range"
        className="metric-range"
        min={min}
        max={max}
        step={step}
        value={value}
        style={{
          background: `linear-gradient(90deg, #14B8A6 0%, #14B8A6 ${pct}%, rgba(255,255,255,0.12) ${pct}%, rgba(255,255,255,0.12) 100%)`
        }}
        onChange={(e) => onChange(clampStep(Number(e.target.value), min, max, step))}
      />
      {hint && <span className="metric-control-hint">{hint}</span>}
    </div>
  );
}
