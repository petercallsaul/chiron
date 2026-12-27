import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import {
  AlertnessCheckView,
  BaselineVitalsView,
  QualityGateView,
  TremorTestView,
} from "./components/KioskViews";
import type { EngineClient } from "./services/engineClient";
import type {
  AlertRecord,
  AssessmentResult,
  AssessmentSession,
  EngineHealth,
  RosterEntry,
  SurgeonProfile,
  TelemetryFrame,
} from "./types/chiron";

vi.mock("./services/firebaseClient", () => ({
  acknowledgeCloudAlert: vi.fn().mockResolvedValue(undefined),
  deleteCloudRosterEntry: vi.fn().mockResolvedValue(undefined),
  fetchCloudAlerts: vi.fn().mockResolvedValue([]),
  fetchCloudAssessments: vi.fn().mockResolvedValue([]),
  fetchCloudRoster: vi.fn().mockResolvedValue([]),
  getFirebaseWebProjectId: vi.fn(() => "chiron-preop-mock"),
  isFirebaseConfigured: vi.fn(() => false),
  saveCloudRosterEntry: vi.fn().mockResolvedValue(undefined),
  signInWithEmail: vi.fn().mockResolvedValue(undefined),
  signOutFirebase: vi.fn().mockResolvedValue(undefined),
  subscribeFirebaseAuthState: vi.fn(() => () => undefined),
}));

const sampleSurgeons: SurgeonProfile[] = [
  {
    surgeon_id: "surg-neuro-01",
    display_name: "Dr. Tariq El-Mansour",
    specialty: "neurosurgery",
    role: "surgeon",
    email: "tariq@chiron-or.org",
    fcm_tokens: [],
  },
  {
    surgeon_id: "surg-card-02",
    display_name: "Dr. Elena Rostova",
    specialty: "cardiac",
    role: "surgeon",
    email: "elena@chiron-or.org",
    fcm_tokens: [],
  },
];

const sampleAssessments: AssessmentResult[] = [
  {
    session_id: "sess-neuro-fit",
    surgeon_id: "surg-neuro-01",
    readiness: "FIT",
    composite_score: 0.14,
    verdicts: [
      {
        signal_name: "vitals",
        status: "OK",
        score: 0.12,
        reasons: ["HR and HRV within surgical baseline"],
        metrics: { hr_bpm: 66, ml_used: 1 },
      },
      {
        signal_name: "tremor",
        status: "OK",
        score: 0.11,
        reasons: ["Tremor PSD below 0.08 deg^2/Hz"],
        metrics: { rms_dps: 0.55 },
      },
    ],
    reasons: ["All physiological and motor baselines nominal"],
    retest_recommended_sec: null,
    replacement_surgeon_id: null,
    replacement_surgeon_name: null,
    created_at_utc: "2026-11-11T08:15:00Z",
  },
  {
    session_id: "sess-card-unfit",
    surgeon_id: "surg-card-02",
    readiness: "UNFIT",
    composite_score: 0.84,
    verdicts: [
      {
        signal_name: "alertness",
        status: "FAIL",
        score: 0.88,
        reasons: ["PERCLOS 24.5% exceeds threshold", "Repeated microsleep blink burst"],
        metrics: { perclos_pct: 24.5, ml_used: 1 },
      },
    ],
    reasons: ["Elevated PERCLOS ocular fatigue detected"],
    retest_recommended_sec: null,
    replacement_surgeon_id: "surg-neuro-01",
    replacement_surgeon_name: "Dr. Tariq El-Mansour",
    created_at_utc: "2026-11-11T08:40:00Z",
  },
];

const sampleAlerts: AlertRecord[] = [
  {
    alert_id: "alt-001",
    session_id: "sess-card-unfit",
    surgeon_id: "surg-card-02",
    readiness: "UNFIT",
    reasons: ["Cardiac OR coverage backup recommended for Dr. Elena Rostova"],
    replacement_surgeon_id: "surg-neuro-01",
    replacement_surgeon_name: "Dr. Tariq El-Mansour",
    acknowledged: false,
    acknowledged_by: null,
    fcm_dispatched: false,
    email_dispatched: false,
    created_at_utc: "2026-11-11T08:40:05Z",
  },
];

const sampleRoster: RosterEntry[] = [
  {
    roster_id: "ros-neuro-1",
    surgeon_id: "surg-neuro-01",
    display_name: "Dr. Tariq El-Mansour",
    specialty: "neurosurgery",
    shift_start_utc: "2026-11-11T06:00:00Z",
    shift_end_utc: "2026-11-11T18:00:00Z",
    available: true,
  },
];

const sampleTelemetry: TelemetryFrame = {
  timestamp_utc: "2026-11-11T09:00:00Z",
  session_id: null,
  mock_profile: "fit",
  camera_mode: "mock",
  sensor_mode: "mock",
  camera_ready: true,
  vitals: {
    hr_bpm: 71.4,
    spo2_pct: 98.7,
    skin_temp_c: 36.4,
    ecg_mv: 0.78,
    ecg_hrv_ms: 52.0,
    timestamp_utc: "2026-11-11T09:00:00Z",
  },
  gyro_dps: [0.42, -0.31, 0.28],
  ear: 0.308,
  mar: 0.145,
  perclos_pct: 4.1,
  head_pitch_deg: -1.8,
  hand_detected: true,
  rppg_hr_bpm: 70.5,
  quality_gate: {
    passed: true,
    face_detected: true,
    luma: 142,
    yaw_deg: 2.1,
    pitch_deg: -1.8,
    roll_deg: 0.4,
    motion_px: 1.9,
    guidance_messages: [],
  },
  stage: "IDLE",
};

function createMockClient(overrides: Partial<EngineClient> = {}): EngineClient {
  const health: EngineHealth = {
    status: "ok",
    mode: "mock",
    version: "0.1.0",
    platform: "win32",
    camera_mode: "mock",
    sensor_mode: "mock",
    camera_ready: true,
    camera_name: "Simulated Camera",
    cloud_enabled: false,
    pending_sync_count: 2,
    fatigue_model_loaded: true,
    stress_model_loaded: true,
  };

  return {
    getHealth: vi.fn().mockResolvedValue(health),
    listSurgeons: vi.fn().mockResolvedValue(sampleSurgeons),
    getCurrentSession: vi.fn().mockResolvedValue(null),
    startSession: vi.fn().mockResolvedValue({
      session_id: "sess-live-1",
      surgeon_id: "surg-neuro-01",
      stage: "CONSENT",
      consent_accepted: false,
      started_at_utc: "2026-11-11T09:00:00Z",
      elapsed_sec: 0,
      stage_elapsed_sec: 0,
      stage_duration_sec: 0,
      mock_profile: "fit",
      result: null,
    } satisfies AssessmentSession),
    submitConsent: vi.fn().mockResolvedValue({
      session_id: "sess-live-1",
      surgeon_id: "surg-neuro-01",
      stage: "QUALITY_GATE",
      consent_accepted: true,
      started_at_utc: "2026-11-11T09:00:00Z",
      elapsed_sec: 1,
      stage_elapsed_sec: 1,
      stage_duration_sec: 20,
      mock_profile: "fit",
      result: null,
    } satisfies AssessmentSession),
    abortSession: vi.fn().mockResolvedValue({
      session_id: "sess-live-1",
      surgeon_id: "surg-neuro-01",
      stage: "ABORTED",
      consent_accepted: true,
      started_at_utc: "2026-11-11T09:00:00Z",
      elapsed_sec: 0,
      stage_elapsed_sec: 0,
      stage_duration_sec: 0,
      mock_profile: "fit",
      result: null,
    } satisfies AssessmentSession),
    listAssessments: vi.fn().mockResolvedValue(sampleAssessments),
    listAlerts: vi.fn().mockResolvedValue(sampleAlerts),
    acknowledgeAlert: vi.fn().mockResolvedValue(sampleAlerts[0]),
    listRoster: vi.fn().mockResolvedValue(sampleRoster),
    upsertRosterEntry: vi.fn().mockResolvedValue(sampleRoster[0]),
    deleteRosterEntry: vi.fn().mockResolvedValue(undefined),
    setMockProfile: vi.fn().mockResolvedValue({}),
    setRuntimeMode: vi.fn().mockResolvedValue(health),
    getCloudStatus: vi.fn().mockResolvedValue({
      cloud_enabled: false,
      credentials_source: "none",
      pending_sync_count: 2,
      mirror_mode: "offline_local_mirror",
    }),
    connectCloud: vi.fn().mockResolvedValue({
      cloud_enabled: false,
      credentials_source: "none",
      pending_sync_count: 2,
      mirror_mode: "offline_local_mirror",
    }),
    flushSyncQueue: vi.fn().mockResolvedValue({ synced: 0 }),
    subscribeTelemetry: vi.fn((onFrame) => {
      onFrame(sampleTelemetry);
      return () => undefined;
    }),
    ...overrides,
  };
}

describe("Figma Light Clinical Workstation UI", () => {
  it("opens and closes CloudModal (.modal-card) from sidebar Cloud & Sync button", async () => {
    const client = createMockClient();
    render(<App engineClient={client} />);

    await waitFor(() => {
      expect(screen.getByText("Home")).toBeInTheDocument();
    });

    const sidebarNav = screen.getByRole("navigation", { name: /Workspace switch/i });
    const cloudNavBtn = within(sidebarNav).getByRole("button", { name: /Cloud & Sync/i });
    fireEvent.click(cloudNavBtn);

    const dialog = await screen.findByRole("dialog");
    expect(dialog.querySelector(".modal-card")).not.toBeNull();
    expect(screen.getByText(/Cloud Sync & Offline Local Mirror/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Close modal/i }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("triggers quick lab scenario pills (Fit/Fatigue/Stress/Tremor) and Force C5 Fail toggle", async () => {
    const setMockProfile = vi.fn().mockResolvedValue({});
    const client = createMockClient({ setMockProfile });
    render(<App engineClient={client} />);

    await waitFor(() => {
      expect(screen.getByRole("group", { name: /Quick scenario presets/i })).toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: "Fatigue" }));
    await waitFor(() => {
      expect(setMockProfile).toHaveBeenCalledWith("caution_fatigue", undefined);
    });

    fireEvent.click(screen.getByRole("button", { name: "Stress" }));
    await waitFor(() => {
      expect(setMockProfile).toHaveBeenCalledWith("unfit_vitals", undefined);
    });

    fireEvent.click(screen.getByRole("button", { name: "Tremor" }));
    await waitFor(() => {
      expect(setMockProfile).toHaveBeenCalledWith("unfit_tremor", undefined);
    });

    const c5Toggle = screen.getByRole("button", { name: "Force C5 Fail" });
    expect(c5Toggle).toHaveAttribute("aria-pressed", "false");
    fireEvent.click(c5Toggle);
    await waitFor(() => {
      expect(setMockProfile).toHaveBeenCalledWith("unfit_tremor", "dark");
    });
    expect(c5Toggle).toHaveAttribute("aria-pressed", "true");

    fireEvent.click(screen.getByRole("button", { name: "Fit" }));
    await waitFor(() => {
      expect(setMockProfile).toHaveBeenCalledWith("fit", "dark");
    });

    fireEvent.click(c5Toggle);
    await waitFor(() => {
      expect(setMockProfile).toHaveBeenCalledWith("fit", "none");
    });
    expect(c5Toggle).toHaveAttribute("aria-pressed", "false");
  });

  it("renders DualTimerHeader across BASELINE, TREMOR, and ALERTNESS timed captures", () => {
    const onAbort = vi.fn();

    const baseRender = render(
      <BaselineVitalsView
        telemetry={sampleTelemetry}
        stageElapsedSec={12}
        stageDurationSec={30}
        totalElapsedSec={12}
        totalDurationSec={80}
        busy={false}
        onAbort={onAbort}
      />,
    );
    expect(screen.getByText("Baseline Timer")).toBeInTheDocument();
    expect(screen.getByText("18s")).toBeInTheDocument();
    expect(screen.getByText("15%")).toBeInTheDocument();
    expect(screen.getByText(/Breathe evenly and keep shoulders relaxed/i)).toBeInTheDocument();
    baseRender.unmount();

    const tremorRender = render(
      <TremorTestView
        telemetry={sampleTelemetry}
        stageElapsedSec={8}
        stageDurationSec={20}
        totalElapsedSec={38}
        totalDurationSec={80}
        busy={false}
        onAbort={onAbort}
      />,
    );
    expect(screen.getByText("Tremor Timer")).toBeInTheDocument();
    expect(screen.getByText("12s")).toBeInTheDocument();
    expect(screen.getByText("48%")).toBeInTheDocument();
    expect(screen.getByText(/Hold your dominant hand steady at chest height/i)).toBeInTheDocument();
    tremorRender.unmount();

    const alertRender = render(
      <AlertnessCheckView
        telemetry={sampleTelemetry}
        stageElapsedSec={10}
        stageDurationSec={30}
        totalElapsedSec={60}
        totalDurationSec={80}
        busy={false}
        onAbort={onAbort}
      />,
    );
    expect(screen.getByText("Alertness Timer")).toBeInTheDocument();
    expect(screen.getByText("20s")).toBeInTheDocument();
    expect(screen.getByText("75%")).toBeInTheDocument();
    expect(screen.getByText(/Look naturally toward the optical lens/i)).toBeInTheDocument();
    alertRender.unmount();
  });

  it("renders RESULT clearance banner and lets supervisor filter by specialty and inspect verdict breakdown", async () => {
    const resultSession: AssessmentSession = {
      session_id: "sess-card-unfit",
      surgeon_id: "surg-card-02",
      stage: "RESULT",
      consent_accepted: true,
      started_at_utc: "2026-11-11T08:38:00Z",
      elapsed_sec: 80,
      stage_elapsed_sec: 30,
      stage_duration_sec: 30,
      mock_profile: "caution_fatigue",
      result: sampleAssessments[1],
    };
    const client = createMockClient({
      getCurrentSession: vi.fn().mockResolvedValue(resultSession),
    });

    render(<App engineClient={client} />);

    expect(await screen.findByText("RESULT: UNFIT")).toBeInTheDocument();
    expect(screen.getByText(/Escalated Replacement Coverage/i)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Start New Screening" })).toBeInTheDocument();

    const dashNav = screen.getByRole("button", { name: /Supervisor Dashboard/i });
    fireEvent.click(dashNav);

    expect(await screen.findByText("Total Screenings")).toBeInTheDocument();
    expect(screen.getByText("Fit Readiness Rate")).toBeInTheDocument();
    expect(screen.getByText("Caution / Unfit Flags")).toBeInTheDocument();
    expect(screen.getByText("Open Alerts")).toBeInTheDocument();

    const specialtySelect = screen.getByLabelText("Filter by specialty");
    fireEvent.change(specialtySelect, { target: { value: "neurosurgery" } });
    expect(screen.getByText("sess-neuro-fit")).toBeInTheDocument();
    expect(screen.queryByText("sess-card-unfit")).not.toBeInTheDocument();

    fireEvent.change(specialtySelect, { target: { value: "ALL" } });
    expect(screen.getByText("sess-card-unfit")).toBeInTheDocument();

    const neuroRow = screen.getByText("sess-neuro-fit").closest("tr");
    expect(neuroRow).not.toBeNull();
    const inspectBtn = within(neuroRow as HTMLElement).getByRole("button", { name: "Inspect" });
    fireEvent.click(inspectBtn);

    expect(await screen.findByText(/Modality Breakdown/i)).toBeInTheDocument();
    expect(screen.getByText(/HR and HRV within surgical baseline/i)).toBeInTheDocument();
    expect(within(neuroRow as HTMLElement).getByRole("button", { name: "Hide" })).toHaveAttribute(
      "aria-expanded",
      "true",
    );

    fireEvent.click(within(neuroRow as HTMLElement).getByRole("button", { name: "Hide" }));
    await waitFor(() => {
      expect(screen.queryByText(/Modality Breakdown/i)).not.toBeInTheDocument();
    });
  });

  it("matches C5 quality gate thresholds with config/chiron_thresholds.yaml", () => {
    const boundaryTelemetry: TelemetryFrame = {
      ...sampleTelemetry,
      quality_gate: {
        passed: false,
        face_detected: true,
        luma: 238,
        yaw_deg: 2,
        pitch_deg: -1,
        roll_deg: 16,
        motion_px: 13,
        guidance_messages: ["Roll angle exceeds 15 deg", "Motion exceeds 12 px"],
      },
    };
    const { container } = render(
      <QualityGateView
        telemetry={boundaryTelemetry}
        stageElapsedSec={3}
        stageDurationSec={20}
        busy={false}
        onAbort={vi.fn()}
      />,
    );

    const illumCard = screen.getByText("Illumination").closest(".c5-item");
    const poseCard = screen.getByText("Head Alignment").closest(".c5-item");
    const motionCard = screen.getByText("Motion Stability").closest(".c5-item");

    expect(illumCard).toHaveClass("is-pass");
    expect(poseCard).toHaveClass("is-warn");
    expect(motionCard).toHaveClass("is-warn");
    expect(container.querySelector(".guidance-pill")).toBeInTheDocument();
  });

  it("surfaces cloud reconnect errors inside CloudModal without unhandled rejections", async () => {
    const connectCloud = vi.fn().mockRejectedValue(new Error("Sidecar cloud socket offline"));
    const client = createMockClient({ connectCloud });
    render(<App engineClient={client} />);

    const cloudTrigger = await screen.findByRole("button", { name: /Offline Local Mirror/i });
    fireEvent.click(cloudTrigger);

    const dialog = await screen.findByRole("dialog", {
      name: /Cloud Sync & Offline Local Mirror/i,
    });
    const reconnectBtn = within(dialog).getByRole("button", { name: /Reconnect/i });
    fireEvent.click(reconnectBtn);

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(
      "Sidecar cloud socket offline",
    );
  });

  it("displays AD8232 ECG telemetry KPI and preserves both side option lists unchanged", async () => {
    const client = createMockClient();
    const { container } = render(<App engineClient={client} />);

    await waitFor(() => {
      expect(screen.getByText("ECG · AD8232")).toBeInTheDocument();
    });
    expect(screen.getByText(/52\.0/)).toBeInTheDocument();
    expect(screen.queryByText(/^GSR$/i)).not.toBeInTheDocument();

    // Right sidebar Optical CV & Inference options preserved intact
    const cvCard = container.querySelector(".cv-sidebar-card") as HTMLElement;
    expect(cvCard).not.toBeNull();
    expect(within(cvCard).getByText("EAR (Eye Aspect Ratio)")).toBeInTheDocument();
    expect(within(cvCard).getByText("PERCLOS (Blink Closure)")).toBeInTheDocument();
    expect(within(cvCard).getByText("Head Pitch")).toBeInTheDocument();
    expect(within(cvCard).getByText("Hand Tremor")).toBeInTheDocument();
    expect(within(cvCard).getByText("rPPG HR")).toBeInTheDocument();
    expect(within(cvCard).getByText("Fatigue Engine")).toBeInTheDocument();
    expect(within(cvCard).getByText("Stress Engine")).toBeInTheDocument();

    // Left sidebar navigation + Lab Simulator toggle preserved intact
    const sidebar = container.querySelector(".desktop-sidebar") as HTMLElement;
    expect(sidebar).not.toBeNull();
    expect(within(sidebar).getByRole("button", { name: /Pre-Op Kiosk/i })).toBeInTheDocument();
    expect(within(sidebar).getByRole("button", { name: /Supervisor Dashboard/i })).toBeInTheDocument();
    expect(within(sidebar).getByRole("button", { name: /Cloud & Sync/i })).toBeInTheDocument();
    expect(within(sidebar).getByRole("button", { name: /Lab Simulator/i })).toBeInTheDocument();
  });

  it("displays specific C5 guidance inside CameraViewport when gate is warn/orange", async () => {
    const warnTelemetry: TelemetryFrame = {
      ...sampleTelemetry,
      quality_gate: {
        passed: false,
        face_detected: true,
        luma: 48,
        yaw_deg: 2.0,
        pitch_deg: 3.0,
        roll_deg: 1.0,
        motion_px: 1.0,
        guidance_messages: ["Increase lighting: scene is too dark"],
      },
    };
    const client = createMockClient({
      subscribeTelemetry: vi.fn((cb) => {
        cb(warnTelemetry);
        return () => undefined;
      }),
    });
    render(<App engineClient={client} />);

    expect(
      await screen.findByText(/Increase lighting: scene is too dark/i),
    ).toBeInTheDocument();
  });

  it("resiliently maintains video viewport on single transient image error without unmounting to placeholder", async () => {
    const { CameraViewport } = await import("./components/StatusShell");
    const getUrl = vi.fn(() => "http://127.0.0.1:8765/api/v1/camera/frame.jpg?t=1");
    const { container } = render(
      <CameraViewport
        telemetry={sampleTelemetry}
        cameraReady={true}
        cameraError={null}
        cameraName="Integrated Webcam"
        cameraMode="opencv"
        getCameraFrameUrl={getUrl}
      />
    );

    const img = container.querySelector(".camera-img");
    expect(img).not.toBeNull();

    // Trigger one transient error
    fireEvent.error(img!);

    // Image should NOT be unmounted immediately
    expect(container.querySelector(".camera-img")).not.toBeNull();
    expect(container.querySelector(".camera-placeholder")).toBeNull();
  });

  it("renders sensor wearing illustration in place of camera during BASELINE stage and allows toggling", async () => {
    const { CameraViewport } = await import("./components/StatusShell");
    const baselineTelemetry: TelemetryFrame = {
      ...sampleTelemetry,
      stage: "BASELINE",
    };
    const getUrl = vi.fn(() => "http://127.0.0.1:8765/api/v1/camera/frame.jpg?t=1");
    const { container } = render(
      <CameraViewport
        telemetry={baselineTelemetry}
        cameraReady={true}
        cameraError={null}
        cameraName="Integrated Webcam"
        cameraMode="opencv"
        getCameraFrameUrl={getUrl}
      />
    );

    // Header updates to Sensor Wearing
    expect(screen.getByText("Sensor Wearing & Placement")).toBeInTheDocument();

    // Sensor diagram is displayed with whole-body protocol, AD8232, PPG, skin temp, and MPU-6050
    expect(screen.getByLabelText("Physiological Sensor Placement Diagram")).toBeInTheDocument();
    expect(screen.getByText(/WHOLE-BODY SENSOR PROTOCOL/i)).toBeInTheDocument();
    expect(screen.getByText(/RA Lead \(Red\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Right Subclavicular/i)).toBeInTheDocument();
    expect(screen.getByText(/LA Lead \(Yellow\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Left Subclavicular/i)).toBeInTheDocument();
    expect(screen.getByText(/RL Ground \(Green\)/i)).toBeInTheDocument();
    expect(screen.getByText(/Right Lower Abdomen/i)).toBeInTheDocument();
    expect(screen.getByText(/PPG \/ Pulse Ox/i)).toBeInTheDocument();
    expect(screen.getAllByText(/Index Finger/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getAllByText(/Skin Temp/i).length).toBeGreaterThanOrEqual(1);
    expect(screen.getByText(/IMU Gyro \/ Accel/i)).toBeInTheDocument();

    // HUD strip has baseline-specific cells
    expect(screen.getByText("ECG Leads")).toBeInTheDocument();
    expect(screen.getByText("PPG Sensor")).toBeInTheDocument();

    // Toggle to camera feed
    const cameraBtn = screen.getByRole("button", { name: "Camera" });
    fireEvent.click(cameraBtn);

    expect(container.querySelector(".camera-img")).not.toBeNull();
    expect(container.querySelector(".sensor-wearing-container")).toBeNull();

    // Toggle back to sensor guide
    const guideBtn = screen.getByRole("button", { name: "Sensor Guide" });
    fireEvent.click(guideBtn);

    expect(screen.getByLabelText("Physiological Sensor Placement Diagram")).toBeInTheDocument();
  });

  it("renders live camera feed reliably without stuck warmup overlay banner", async () => {
    const { CameraViewport } = await import("./components/StatusShell");
    const getUrl = vi.fn((opts?: { overlay?: boolean; mirror?: boolean; bust?: number }) =>
      `http://127.0.0.1:8765/api/v1/camera/frame.jpg?bust=${opts?.bust ?? 0}`
    );

    // 1. Live camera feed ready with vision warming up
    const { container, rerender } = render(
      <CameraViewport
        telemetry={sampleTelemetry}
        cameraReady
        cameraError={null}
        cameraName="USB Camera"
        cameraMode="opencv"
        visionWarming
        getCameraFrameUrl={getUrl}
      />
    );

    const img = container.querySelector(".camera-img");
    expect(img).not.toBeNull();
    expect(img).toHaveAttribute("alt", "Live camera preview");
    expect(img).toHaveAttribute(
      "src",
      expect.stringContaining("/api/v1/camera/frame.jpg")
    );

    // Verify stuck warmup banner is eliminated and non-blocking float pill is used
    expect(container.querySelector(".camera-warmup-banner")).toBeNull();
    expect(screen.getByText(/Warming up MediaPipe models/i)).toBeInTheDocument();

    // 2. Camera not ready shows initial placeholder without stuck banner
    rerender(
      <CameraViewport
        telemetry={sampleTelemetry}
        cameraReady={false}
        cameraError={null}
        cameraName="USB Camera"
        cameraMode="opencv"
        visionWarming={false}
        getCameraFrameUrl={getUrl}
      />
    );

    expect(screen.getByText("Initializing Optical Feed...")).toBeInTheDocument();
    expect(container.querySelector(".camera-warmup-banner")).toBeNull();

    // 3. Camera with explicit error displays error message
    rerender(
      <CameraViewport
        telemetry={sampleTelemetry}
        cameraReady={false}
        cameraError="Device disconnected"
        cameraName="USB Camera"
        cameraMode="opencv"
        visionWarming={false}
        getCameraFrameUrl={getUrl}
      />
    );

    expect(screen.getByText("Camera Unavailable")).toBeInTheDocument();
    expect(screen.getByText("Device disconnected")).toBeInTheDocument();
    expect(container.querySelector(".camera-warmup-banner")).toBeNull();
  });

  it("instantly falls back from stream.mjpg to sequential frame.jpg on image error without stuck banner or broken icon", async () => {
    const { CameraViewport } = await import("./components/StatusShell");
    const getStreamUrl = vi.fn(() => "http://127.0.0.1:8765/api/v1/camera/stream.mjpg?overlay=1&mirror=1");
    const getFrameUrl = vi.fn((opts?: { overlay?: boolean; mirror?: boolean; bust?: number }) =>
      `http://127.0.0.1:8765/api/v1/camera/frame.jpg?bust=${opts?.bust ?? 0}`
    );

    const { container } = render(
      <CameraViewport
        telemetry={sampleTelemetry}
        cameraReady
        cameraError={null}
        cameraName="USB Camera"
        cameraMode="opencv"
        visionWarming={false}
        getCameraStreamUrl={getStreamUrl}
        getCameraFrameUrl={getFrameUrl}
      />
    );

    // Initial attempt connects to stream.mjpg
    let img = container.querySelector(".camera-img") as HTMLImageElement;
    expect(img).not.toBeNull();
    expect(img.src).toContain("/api/v1/camera/stream.mjpg");

    // When MJPEG stream drops or fails, trigger error event
    fireEvent.error(img);

    // Instantly falls back to sequential frame.jpg loader
    img = container.querySelector(".camera-img") as HTMLImageElement;
    expect(img).not.toBeNull();
    expect(img.src).toContain("/api/v1/camera/frame.jpg");
    expect(container.querySelector(".camera-warmup-banner")).toBeNull();
  });
});
