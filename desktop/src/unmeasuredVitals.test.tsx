import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { SensorWearingIllustration, Sparkline } from "./components/StatusShell";
import type { TelemetryFrame } from "./types/chiron";

const unworn = {
  vitals: { hr_bpm: null, spo2_pct: null, skin_temp_c: null, ecg_mv: null, ecg_hrv_ms: null, timestamp_utc: "" },
  gyro_dps: null,
} as unknown as TelemetryFrame;

afterEach(cleanup);

describe("unmeasured vitals", () => {
  it.each([["no telemetry", null], ["unworn sensors", unworn]])("shows no invented numbers with %s", (_name, frame) => {
    const { container } = render(<SensorWearingIllustration telemetry={frame} />);
    expect(container.textContent).not.toMatch(/98\.5%|33\.6°C|Contact OK/);
    expect(screen.getByText(/No skin contact/)).toBeInTheDocument();
    expect(screen.getByText(/No pulse/)).toBeInTheDocument();
    expect(screen.getByText(/Disconnected/)).toBeInTheDocument();
  });

  it("draws no trend line without data", () => {
    const { container } = render(<Sparkline values={[]} min={0} max={1} />);
    expect(container.querySelector("svg")).toBeNull();
  });
});
