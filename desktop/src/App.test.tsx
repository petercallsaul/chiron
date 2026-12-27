import { act, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import App from "./App";
import { CameraViewport } from "./components/StatusShell";
import type { EngineClient } from "./services/engineClient";
import * as firebaseClient from "./services/firebaseClient";
import type {
  AlertRecord,
  AssessmentResult,
  AssessmentSession,
  EngineHealth,
  RosterEntry,
  SurgeonProfile,
  TelemetryFrame,
} from "./types/chiron";

const mockHealth: EngineHealth = {
  status: "ok",
  version: "0.1.0",
  mode: "mock",
  platform: "windows",
  pending_sync_count: 1,
  cloud_enabled: false,
};

const sampleFrame: TelemetryFrame = {
  session_id: null,
  stage: "IDLE",
  vitals: {
    hr_bpm: 71.2,
    spo2_pct: 98.4,
    skin_temp_c: 36.4,
    ecg_mv: 0.85,
    ecg_hrv_ms: 54.0,
    timestamp_utc: "2026-11-11T10:00:00Z",
  },
  gyro_dps: [0.1, -0.2, 0.05],
  quality_gate: {
    passed: true,
    face_detected: true,
    luma: 136,
    yaw_deg: 1.5,
    pitch_deg: -1.0,
    roll_deg: 0.5,
    motion_px: 1.1,
    guidance_messages: [],
  },
  mock_profile: "fit",
  timestamp_utc: "2026-11-11T10:00:00Z",
};

const sampleSurgeons: SurgeonProfile[] = [
  {
    surgeon_id: "surgeon-demo-01",
    display_name: "Dr. Tariq El-Mansour",
    specialty: "cardiac",
    role: "surgeon",
    email: "tariq@chiron-demo.local",
    fcm_tokens: [],
  },
];

const sampleUnfitResult: AssessmentResult = {
  session_id: "sess-unfit-1",
  surgeon_id: "surgeon-demo-01",
  readiness: "UNFIT",
  composite_score: 0.72,
  verdicts: [
    {
      signal_name: "tremor",
      status: "FAIL",
      score: 0.92,
      reasons: ["6.5 Hz tremor exceeds limit"],
      metrics: { gyro_band_power: 4.8 },
    },
  ],
  reasons: ["[tremor] 6.5 Hz tremor exceeds limit"],
  retest_recommended_sec: null,
  replacement_surgeon_id: "surg-cardiac-02",
  replacement_surgeon_name: "Dr. Nadia Hassan",
  created_at_utc: "2026-11-11T10:05:00Z",
};

const sampleCautionResult: AssessmentResult = {
  session_id: "sess-caution-1",
  surgeon_id: "surgeon-demo-01",
  readiness: "CAUTION",
  composite_score: 0.44,
  verdicts: [
    {
      signal_name: "fatigue",
      status: "WARN",
      score: 0.61,
      reasons: ["PERCLOS elevated (0.21)"],
      metrics: { fatigue_prob: 0.61 },
    },
  ],
  reasons: ["[fatigue] PERCLOS elevated (0.21)"],
  retest_recommended_sec: 900,
  replacement_surgeon_id: null,
  replacement_surgeon_name: null,
  created_at_utc: "2026-11-11T10:02:00Z",
};

const sampleRoster: RosterEntry[] = [
  {
    roster_id: "roster-cardiac-02",
    surgeon_id: "surg-cardiac-02",
    display_name: "Dr. Nadia Hassan",
    specialty: "cardiac",
    shift_start_utc: "2026-11-11T06:00:00Z",
    shift_end_utc: "2026-11-11T18:00:00Z",
    available: true,
  },
];

const sampleAlerts: AlertRecord[] = [
  {
    alert_id: "alert-01",
    session_id: "sess-unfit-1",
    surgeon_id: "surgeon-demo-01",
    readiness: "UNFIT",
    reasons: ["[tremor] 6.5 Hz tremor exceeds limit"],
    replacement_surgeon_id: "surg-cardiac-02",
    replacement_surgeon_name: "Dr. Nadia Hassan",
    acknowledged: false,
    fcm_dispatched: false,
    email_dispatched: false,
    created_at_utc: "2026-11-11T10:05:00Z",
  },
];

function makeFakeClient(overrides: Partial<EngineClient> = {}): EngineClient {
  const defaultConsentSession: AssessmentSession = {
    session_id: "sess-test",
    surgeon_id: "surgeon-demo-01",
    stage: "CONSENT",
    consent_accepted: false,
    started_at_utc: "2026-11-11T10:00:00Z",
    elapsed_sec: 0,
    mock_profile: "fit",
  };
  return {
    getHealth: vi.fn().mockResolvedValue(mockHealth),
    getCurrentSession: vi.fn().mockResolvedValue(null),
    startSession: vi.fn().mockResolvedValue(defaultConsentSession),
    submitConsent: vi.fn().mockResolvedValue({
      ...defaultConsentSession,
      stage: "RESULT",
      consent_accepted: true,
      elapsed_sec: 1.5,
      result: sampleUnfitResult,
    }),
    abortSession: vi.fn().mockResolvedValue({
      ...defaultConsentSession,
      stage: "ABORTED",
    }),
    setMockProfile: vi
      .fn()
      .mockResolvedValue({ profile: "unfit_vitals", camera_defect: "none" }),
    listAssessments: vi.fn().mockResolvedValue([sampleCautionResult, sampleUnfitResult]),
    listAlerts: vi.fn().mockResolvedValue(sampleAlerts),
    acknowledgeAlert: vi.fn().mockResolvedValue({ acknowledged: true, alert_id: "alert-01" }),
    listRoster: vi.fn().mockResolvedValue(sampleRoster),
    upsertRosterEntry: vi.fn().mockImplementation(async (entry) => entry),
    deleteRosterEntry: vi
      .fn()
      .mockResolvedValue({ deleted: true, roster_id: "roster-cardiac-02" }),
    listSurgeons: vi.fn().mockResolvedValue(sampleSurgeons),
    flushSyncQueue: vi
      .fn()
      .mockResolvedValue({ flushed: 1, pending_sync_count: 0, cloud_enabled: false }),
    subscribeTelemetry: vi.fn((onFrame) => {
      onFrame(sampleFrame);
      return () => {};
    }),
    ...overrides,
  };
}

describe("Chiron Desktop App", () => {
  it("renders clinical screening kiosk mode and switches across supervisor dashboard tabs", async () => {
    const client = makeFakeClient();
    render(<App engineClient={client} />);

    await waitFor(() => {
      expect(screen.getByText(/Engine Connected/i)).toBeInTheDocument();
    });
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/Pre-Op Readiness/i);
    expect(screen.getByText(/71\.2/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Supervisor Dashboard/i }));
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      /Supervisor Command Center/i
    );
    expect(await screen.findByText(/sess-unfit-1/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: /On-Call Roster/i }));
    expect(await screen.findByText(/Dr\. Nadia Hassan/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: /Add On-Call Surgeon/i }));
    await waitFor(() => {
      expect(client.upsertRosterEntry).toHaveBeenCalledTimes(1);
    });

    fireEvent.click(screen.getByRole("tab", { name: /Alert Log/i }));
    fireEvent.click(await screen.findByRole("button", { name: /Acknowledge/i }));
    await waitFor(() => {
      expect(client.acknowledgeAlert).toHaveBeenCalledWith("alert-01", "sup-admin-01");
    });

    fireEvent.click(screen.getByRole("tab", { name: /Model Analytics/i }));
    expect(await screen.findByText(/UTA-RLDD Fatigue Classifier/i)).toBeInTheDocument();
    expect(screen.getByText(/WESAD Stress Classifier/i)).toBeInTheDocument();
    expect(screen.getByText(/84\.63%/i)).toBeInTheDocument();
    expect(screen.getByText(/86\.42%/i)).toBeInTheDocument();
  });

  it("displays UNFIT escalation banner with suggested on-call replacement after consent", async () => {
    const client = makeFakeClient();
    render(<App engineClient={client} />);

    fireEvent.click(await screen.findByRole("button", { name: /Start Pre-Op Screening/i }));
    fireEvent.click(await screen.findByRole("button", { name: /I Consent/i }));

    expect(await screen.findByText(/RESULT: UNFIT/i)).toBeInTheDocument();
    expect(screen.getByText(/Dr\. Nadia Hassan/i)).toBeInTheDocument();
  });

  it("displays CAUTION rest cooldown countdown when retest_recommended_sec is present", async () => {
    const client = makeFakeClient({
      getCurrentSession: vi.fn().mockResolvedValue({
        session_id: "sess-caution-1",
        surgeon_id: "surgeon-demo-01",
        stage: "RESULT",
        consent_accepted: true,
        started_at_utc: "2026-11-11T10:00:00Z",
        elapsed_sec: 1.5,
        mock_profile: "caution_fatigue",
        result: sampleCautionResult,
      }),
    });
    render(<App engineClient={client} />);

    expect(await screen.findByText(/RESULT: CAUTION/i)).toBeInTheDocument();
    expect(screen.getByText(/15:00/)).toBeInTheDocument();
  });

  it("changes mock scenario profile and camera defect through engine client", async () => {
    const client = makeFakeClient();
    render(<App engineClient={client} />);

    const select = await screen.findByLabelText(/Simulation Profile/i);
    fireEvent.change(select, { target: { value: "unfit_vitals" } });
    await waitFor(() => {
      expect(client.setMockProfile).toHaveBeenCalledWith("unfit_vitals", undefined);
    });

    const camSelect = screen.getByLabelText(/C5 Camera Condition/i);
    fireEvent.change(camSelect, { target: { value: "dark" } });
    await waitFor(() => {
      expect(client.setMockProfile).toHaveBeenCalledWith("unfit_vitals", "dark");
    });
  });

  it("retries initial health and catalog sync automatically while local sidecar boots", async () => {
    let healthCalls = 0;
    const client = makeFakeClient({
      getHealth: vi.fn().mockImplementation(async () => {
        healthCalls += 1;
        if (healthCalls <= 2) {
          throw new Error("connect ECONNREFUSED 127.0.0.1:8765");
        }
        return mockHealth;
      }),
      listSurgeons: vi.fn().mockImplementation(async () => {
        if (healthCalls <= 2) {
          throw new Error("connect ECONNREFUSED 127.0.0.1:8765");
        }
        return sampleSurgeons;
      }),
      subscribeTelemetry: vi.fn((onFrame, onError) => {
        onError?.();
        const t = setTimeout(() => onFrame(sampleFrame), 1100);
        return () => clearTimeout(t);
      }),
    });

    render(<App engineClient={client} />);

    expect(screen.getByText(/^Connecting$/i)).toBeInTheDocument();

    await waitFor(
      () => {
        expect(screen.getByText(/Engine Connected \(mock\)/i)).toBeInTheDocument();
        expect(screen.getByRole("option", { name: /Dr\. Tariq El-Mansour/i })).toBeInTheDocument();
        expect(screen.getByText(/Sidecar ready: mock mode on windows/i)).toBeInTheDocument();
      },
      { timeout: 3000 }
    );
  });

  it("switches between Live Webcam and Simulator camera modes and reports webcam errors", async () => {
    const setRuntimeMode = vi
      .fn()
      .mockResolvedValueOnce({
        ...mockHealth,
        camera_mode: "opencv",
        sensor_mode: "mock",
        camera_ready: false,
        camera_error: "No physical webcam opened at device index 0",
      })
      .mockResolvedValueOnce({
        ...mockHealth,
        camera_mode: "mock",
        sensor_mode: "mock",
        camera_ready: true,
        camera_error: null,
      });

    const client = makeFakeClient({ setRuntimeMode });
    render(<App engineClient={client} />);

    const webcamBtn = await screen.findByRole("button", { name: /^Live Webcam$/i });
    fireEvent.click(webcamBtn);

    await waitFor(() => {
      expect(setRuntimeMode).toHaveBeenCalledWith({
        camera_mode: "opencv",
        persist: true,
      });
    });

    expect(
      await screen.findByText(/Webcam error: No physical webcam opened at device index 0/i)
    ).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Dismiss/i }));
    await waitFor(() => {
      expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    });

    fireEvent.click(screen.getByRole("button", { name: /^Simulator$/i }));
    await waitFor(() => {
      expect(setRuntimeMode).toHaveBeenCalledWith({
        camera_mode: "mock",
        persist: true,
      });
    });
  });

  it("opens Cloud Sync diagnostics modal when clicking Offline Local Mirror pill", async () => {
    const getCloudStatus = vi.fn().mockResolvedValue({
      cloud_enabled: false,
      project_id: "chiron-preop-demo",
      credentials_configured: false,
      credentials_path: null,
      pending_sync_count: 1,
      last_error: "GOOGLE_APPLICATION_CREDENTIALS not configured.",
    });
    const connectCloud = vi.fn().mockResolvedValue({
      cloud_enabled: false,
      project_id: "chiron-preop-demo",
      credentials_configured: false,
      credentials_path: null,
      pending_sync_count: 1,
      last_error: "GOOGLE_APPLICATION_CREDENTIALS still missing.",
    });

    const client = makeFakeClient({ getCloudStatus, connectCloud });
    render(<App engineClient={client} />);

    const offlinePill = await screen.findByRole("button", { name: /Offline Local Mirror/i });
    fireEvent.click(offlinePill);

    expect(
      await screen.findByRole("dialog", { name: /Cloud Sync & Offline Local Mirror/i })
    ).toBeInTheDocument();
    expect(screen.getByText(/GOOGLE_APPLICATION_CREDENTIALS not configured/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Reconnect/i }));
    await waitFor(() => {
      expect(connectCloud).toHaveBeenCalledTimes(1);
    });
    expect(
      await screen.findByText(/GOOGLE_APPLICATION_CREDENTIALS still missing/i)
    ).toBeInTheDocument();

    fireEvent.keyDown(window, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
    });
  });

  it("shows Web Auth · Local Mirror pill instead of green Cloud Sync when signed in without Admin key and deletes cloud roster", async () => {
    const subSpy = vi.spyOn(firebaseClient, "subscribeFirebaseAuthState").mockImplementation((cb) => {
      cb({ uid: "sup-uid-1", email: "chief@hospital.org" } as never);
      return () => {};
    });
    const cfgSpy = vi.spyOn(firebaseClient, "isFirebaseConfigured").mockReturnValue(true);
    const fetchAssessSpy = vi.spyOn(firebaseClient, "fetchCloudAssessments").mockResolvedValue([]);
    const fetchAlertSpy = vi.spyOn(firebaseClient, "fetchCloudAlerts").mockResolvedValue([]);
    const fetchRosterSpy = vi.spyOn(firebaseClient, "fetchCloudRoster").mockResolvedValue(sampleRoster);
    const deleteCloudSpy = vi.spyOn(firebaseClient, "deleteCloudRosterEntry").mockResolvedValue();

    const deleteRosterEntry = vi.fn().mockResolvedValue({ deleted: true, roster_id: "roster-cardiac-02" });
    const client = makeFakeClient({ deleteRosterEntry });

    try {
      render(<App engineClient={client} />);

      expect(await screen.findByRole("button", { name: /Web Auth · Local Mirror/i })).toBeInTheDocument();
      expect(screen.queryByRole("button", { name: /Cloud Sync Active/i })).not.toBeInTheDocument();

      fireEvent.click(screen.getByRole("button", { name: /Supervisor Dashboard/i }));
      fireEvent.click(screen.getByRole("tab", { name: /On-Call Roster/i }));

      // Default form fields must sync to the loaded surgeon, not hardcoded mismatched defaults.
      expect(screen.getByLabelText(/Surgeon ID/i)).toHaveValue("surgeon-demo-01");
      expect(screen.getByLabelText(/Display Name/i)).toHaveValue("Dr. Tariq El-Mansour");

      fireEvent.click(await screen.findByRole("button", { name: /^Remove$/i }));
      await waitFor(() => {
        expect(deleteRosterEntry).toHaveBeenCalledWith("roster-cardiac-02");
        expect(deleteCloudSpy).toHaveBeenCalledWith("roster-cardiac-02");
      });
    } finally {
      subSpy.mockRestore();
      cfgSpy.mockRestore();
      fetchAssessSpy.mockRestore();
      fetchAlertSpy.mockRestore();
      fetchRosterSpy.mockRestore();
      deleteCloudSpy.mockRestore();
    }
  });

  it("clears pending CameraViewport refresh and retry timers cleanly on unmount", () => {
    vi.useFakeTimers();
    const clearTimeoutSpy = vi.spyOn(window, "clearTimeout");
    const getCameraFrameUrl = vi.fn(
      (opts?: { overlay?: boolean; mirror?: boolean; bust?: number }) =>
        `http://127.0.0.1:8765/api/v1/camera/frame?bust=${opts?.bust ?? 0}`
    );

    try {
      const { unmount } = render(
        <CameraViewport
          telemetry={sampleFrame}
          cameraReady
          cameraError={null}
          cameraName="Simulated Camera"
          cameraMode="mock"
          getCameraFrameUrl={getCameraFrameUrl}
        />
      );

      const img = screen.getByAltText(/Simulated optical preview/i);
      const bustAfterMount = getCameraFrameUrl.mock.lastCall?.[0]?.bust ?? 0;

      // Normal mounted load advances bust after the mock 340ms cadence.
      fireEvent.load(img);
      expect(getCameraFrameUrl.mock.lastCall?.[0]?.bust).toBe(bustAfterMount);
      act(() => {
        vi.advanceTimersByTime(340);
      });
      expect(getCameraFrameUrl.mock.lastCall?.[0]?.bust).toBe(bustAfterMount + 1);

      // Schedule next refresh, then unmount before 340ms elapses.
      fireEvent.load(img);
      const callsBeforeUnmount = getCameraFrameUrl.mock.calls.length;
      unmount();
      expect(clearTimeoutSpy).toHaveBeenCalled();

      act(() => {
        vi.advanceTimersByTime(1000);
      });
      expect(getCameraFrameUrl.mock.calls.length).toBe(callsBeforeUnmount);
      expect(getCameraFrameUrl).not.toHaveBeenCalledWith(
        expect.objectContaining({ bust: bustAfterMount + 2 })
      );

      // Also verify pending error-retry timer (900ms) is canceled on unmount.
      clearTimeoutSpy.mockClear();
      const retryRender = render(
        <CameraViewport
          telemetry={sampleFrame}
          cameraReady
          cameraError={null}
          cameraName="Simulated Camera"
          cameraMode="mock"
          getCameraFrameUrl={getCameraFrameUrl}
        />
      );
      const retryImg = screen.getByAltText(/Simulated optical preview/i);
      fireEvent.error(retryImg);
      const callsBeforeRetryUnmount = getCameraFrameUrl.mock.calls.length;
      retryRender.unmount();
      expect(clearTimeoutSpy).toHaveBeenCalled();
      act(() => {
        vi.advanceTimersByTime(1500);
      });
      expect(getCameraFrameUrl.mock.calls.length).toBe(callsBeforeRetryUnmount);

      // Verify switching cameraMode cancels pending timer and inline callbacks do not loop.
      let inlineCalls = 0;
      const modeRender = render(
        <CameraViewport
          telemetry={sampleFrame}
          cameraReady
          cameraError={null}
          cameraName="Simulated Camera"
          cameraMode="mock"
          getCameraFrameUrl={(opts) => {
            inlineCalls += 1;
            return `http://127.0.0.1:8765/api/v1/camera/frame?bust=${opts?.bust ?? 0}`;
          }}
        />
      );
      const callsAfterInit = inlineCalls;
      expect(callsAfterInit).toBeLessThan(10);
      fireEvent.load(screen.getByAltText(/Simulated optical preview/i));
      clearTimeoutSpy.mockClear();
      modeRender.rerender(
        <CameraViewport
          telemetry={sampleFrame}
          cameraReady
          cameraError={null}
          cameraName="Webcam 0"
          cameraMode="opencv"
          getCameraFrameUrl={(opts) => {
            inlineCalls += 1;
            return `http://127.0.0.1:8765/api/v1/camera/frame?bust=${opts?.bust ?? 0}`;
          }}
        />
      );
      expect(clearTimeoutSpy).toHaveBeenCalled();
      expect(screen.getByAltText(/Live camera preview/i)).toBeInTheDocument();
      modeRender.unmount();
    } finally {
      clearTimeoutSpy.mockRestore();
      vi.useRealTimers();
    }
  });

  it("pins camera viewport at top in IDLE and opens Step 1 Check-In and Step 2 Consent as popup dialogs", async () => {
    const client = makeFakeClient({
      listSurgeons: vi.fn().mockResolvedValue([
        ...sampleSurgeons,
        {
          surgeon_id: "surgeon-demo-02",
          display_name: "Dr. Nadia Hassan",
          specialty: "neurosurgery",
          role: "surgeon",
          email: "nadia@chiron-demo.local",
          fcm_tokens: [],
        },
      ]),
    });
    const { container } = render(<App engineClient={client} />);

    await waitFor(() => {
      expect(screen.getByText(/Engine Connected/i)).toBeInTheDocument();
    });

    // Camera-first layout: slim check-in strip + camera viewport live at top of workstation-left-col
    const leftCol = container.querySelector(".workstation-left-col") as HTMLElement;
    expect(leftCol).not.toBeNull();
    const checkInStrip = leftCol.querySelector(".checkin-strip") as HTMLElement;
    const cameraPanel = leftCol.querySelector(".camera-panel") as HTMLElement;
    expect(checkInStrip).not.toBeNull();
    expect(cameraPanel).not.toBeNull();
    expect(
      Boolean(
        checkInStrip.compareDocumentPosition(cameraPanel) &
          Node.DOCUMENT_POSITION_FOLLOWING
      )
    ).toBe(true);

    // No giant inline hero-idle-card pushing the camera down before opening popup
    expect(container.querySelector(".hero-idle-card")).toBeNull();

    // Opening Step 1 Check-In popup shows the full Step 1 modal dialog
    const openCheckInBtn = screen.getByRole("button", { name: /Check-In \/ Surgeon/i });
    fireEvent.click(openCheckInBtn);
    const step1Dialog = await screen.findByRole("dialog", { name: /Pre-Op Surgeon Check-In/i });
    expect(step1Dialog).toHaveAttribute("aria-modal", "true");
    expect(within(step1Dialog).getByText(/60s Dual-Modal Screening/i)).toBeInTheDocument();

    const surgeonSelect = within(step1Dialog).getByLabelText(/Operating Surgeon/i);
    fireEvent.change(surgeonSelect, { target: { value: "surgeon-demo-02" } });
    fireEvent.click(within(step1Dialog).getByRole("button", { name: /^Done$/i }));
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: /Pre-Op Surgeon Check-In/i })).not.toBeInTheDocument();
    });

    // Clicking Step 1 inside ScreeningStepper can also reopen Step 1 popup in IDLE
    const stepperNav = screen.getByRole("navigation", { name: /Pre-operative screening stages/i });
    fireEvent.click(within(stepperNav).getByRole("button", { name: /Check-In/i }));
    const reopenedDialog = await screen.findByRole("dialog", { name: /Pre-Op Surgeon Check-In/i });
    fireEvent.keyDown(reopenedDialog, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("dialog", { name: /Pre-Op Surgeon Check-In/i })).not.toBeInTheDocument();
    });

    // Starting screening opens Step 2 Consent inside a modal dialog while camera stays mounted
    fireEvent.click(screen.getByRole("button", { name: /Start Pre-Op Screening/i }));
    const consentDialog = await screen.findByRole("dialog", {
      name: /Sensor & Optical Capture Consent/i,
    });
    expect(consentDialog).toHaveAttribute("aria-modal", "true");
    expect(within(consentDialog).getByText(/AD8232 Single-Lead ECG/i)).toBeInTheDocument();
    expect(container.querySelector(".camera-panel")).not.toBeNull();
  });
});
