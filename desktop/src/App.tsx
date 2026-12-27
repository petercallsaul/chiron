import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CloudModal } from "./components/CloudModal";
import {
  AlertsLogView,
  AssessmentsTableView,
  DashboardSummaryCards,
  ModelAnalyticsView,
  RosterManagementView,
  type DashboardTab,
} from "./components/DashboardViews";
import {
  IconCamera,
  IconCheckup,
  IconCloud,
  IconCloudOff,
  IconHospital,
  IconChironMark,
  IconMicroscope,
  IconRefresh,
} from "./components/Icons";
import {
  AlertnessCheckView,
  BaselineVitalsView,
  KioskCheckInModal,
  KioskCheckInStrip,
  KioskConsentView,
  LiveBiometricSidebar,
  QualityGateView,
  ScreeningResultView,
  ScreeningStepper,
  TremorTestView,
} from "./components/KioskViews";
import { CameraViewport, StatusPill } from "./components/StatusShell";
import { HttpEngineClient, type EngineClient } from "./services/engineClient";
import {
  acknowledgeCloudAlert,
  deleteCloudRosterEntry,
  fetchCloudAlerts,
  fetchCloudAssessments,
  fetchCloudRoster,
  getFirebaseWebProjectId,
  isFirebaseConfigured,
  saveCloudRosterEntry,
  signInWithEmail,
  signOutFirebase,
  subscribeFirebaseAuthState,
} from "./services/firebaseClient";
import type {
  AlertRecord,
  AssessmentResult,
  AssessmentSession,
  AssessmentStage,
  CameraDefect,
  CloudDiagnosticStatus,
  EngineHealth,
  MockProfile,
  ModelAnalyticsSummary,
  RosterEntry,
  SurgeonProfile,
  TelemetryFrame,
} from "./types/chiron";

const defaultEngineClient = new HttpEngineClient();

const STAGE_DEFAULT_DURATION: Record<string, number> = {
  QUALITY_GATE: 20,
  BASELINE: 30,
  TREMOR: 20,
  ALERTNESS: 30,
};

const QUICK_SCENARIOS: { label: string; profile: MockProfile }[] = [
  { label: "Fit", profile: "fit" },
  { label: "Fatigue", profile: "caution_fatigue" },
  { label: "Stress", profile: "unfit_vitals" },
  { label: "Tremor", profile: "unfit_tremor" },
];

function computeTotalElapsedSec(session: AssessmentSession | null): number {
  if (!session) return 0;
  const elapsed = session.stage_elapsed_sec ?? 0;
  switch (session.stage) {
    case "BASELINE":
      return elapsed;
    case "TREMOR":
      return 30 + elapsed;
    case "ALERTNESS":
      return 50 + elapsed;
    case "RESULT":
      return 80;
    default:
      return 0;
  }
}

function getSurgeonInitials(displayName?: string | null): string {
  if (!displayName) return "TM";
  const parts = displayName
    .replace(/^Dr\.?\s+/i, "")
    .trim()
    .split(/[\s-]+/)
    .filter(Boolean);
  if (parts.length === 0) return "MD";
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return `${parts[0][0]}${parts[1][0]}`.toUpperCase();
}

export default function App({ engineClient = defaultEngineClient }: { engineClient?: EngineClient }) {
  const [viewTab, setViewTab] = useState<"kiosk" | "dashboard">("kiosk");
  const [dashTab, setDashTab] = useState<DashboardTab>("overview");
  const [health, setHealth] = useState<EngineHealth | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryFrame | null>(null);
  const [history, setHistory] = useState<{
    hr: number[];
    spo2: number[];
    temp: number[];
    ecg: number[];
    gyro: number[];
  }>({ hr: [], spo2: [], temp: [], ecg: [], gyro: [] });

  const [surgeons, setSurgeons] = useState<SurgeonProfile[]>([]);
  const [selectedSurgeonId, setSelectedSurgeonId] = useState("");
  const [session, setSession] = useState<AssessmentSession | null>(null);
  const [assessments, setAssessments] = useState<AssessmentResult[]>([]);
  const [alerts, setAlerts] = useState<AlertRecord[]>([]);
  const [roster, setRoster] = useState<RosterEntry[]>([]);
  const [modelAnalytics, setModelAnalytics] = useState<ModelAnalyticsSummary | null>(null);

  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const [dismissedCamErr, setDismissedCamErr] = useState<string | null>(null);

  const [mockProfile, setMockProfile] = useState<MockProfile>("fit");
  const [c5Condition, setC5Condition] = useState<CameraDefect>("none");
  const [c5Explicit, setC5Explicit] = useState(false);
  const [labOpen, setLabOpen] = useState<boolean>(true);
  const modeInitializedRef = useRef(false);

  const [cloudModalOpen, setCloudModalOpen] = useState(false);
  const [checkInModalOpen, setCheckInModalOpen] = useState(false);
  const [cloudError, setCloudError] = useState<string | null>(null);
  const [cloudStatus, setCloudStatus] = useState<CloudDiagnosticStatus | null>(null);
  const [cloudUserUid, setCloudUserUid] = useState<string | null>(null);
  const [cloudUserEmail, setCloudUserEmail] = useState<string | null>(null);

  const sessionHydratedRef = useRef(false);
  const healthLoadedRef = useRef(false);
  const analyticsLoadedRef = useRef(false);
  const bootRetryTimerRef = useRef<number | null>(null);
  const mountedRef = useRef(true);

  const stage: AssessmentStage = session?.stage ?? "IDLE";
  const cameraMode = health?.camera_mode ?? telemetry?.camera_mode ?? health?.mode ?? "mock";
  const sensorMode = telemetry?.sensor_mode ?? health?.sensor_mode ?? "mock";
  const isMockCamera = cameraMode === "mock";
  const cameraReady = Boolean(health?.camera_ready ?? telemetry?.camera_ready ?? isMockCamera);
  const cameraError = health?.camera_error ?? null;
  const visibleCamError = cameraError && cameraError !== dismissedCamErr ? cameraError : null;

  useEffect(() => {
    if (!health || modeInitializedRef.current) return;
    modeInitializedRef.current = true;
    const initialCam = health.camera_mode ?? health.mode ?? "mock";
    setLabOpen(initialCam === "mock");
  }, [health]);

  useEffect(() => {
    const unsub = subscribeFirebaseAuthState((user) => {
      if (!mountedRef.current) return;
      setCloudUserUid(user?.uid ?? null);
      setCloudUserEmail(user?.email ?? null);
    });
    return () => unsub();
  }, []);

  const loadCatalog = useCallback(async () => {
    try {
      const [h, surgs, assmts, alts, rstr] = await Promise.all([
        engineClient.getHealth(),
        engineClient.listSurgeons(),
        engineClient.listAssessments(),
        engineClient.listAlerts(),
        engineClient.listRoster(),
      ]);
      if (!mountedRef.current) return;

      setHealth(h);
      healthLoadedRef.current = true;
      setSurgeons(surgs);
      setSelectedSurgeonId((prev) => {
        if (prev && surgs.some((s) => s.surgeon_id === prev)) return prev;
        const firstSurgeon = surgs.find((s) => s.role === "surgeon") ?? surgs[0];
        return firstSurgeon?.surgeon_id ?? "";
      });

      let mergedAssessments = assmts;
      let mergedAlerts = alts;
      let mergedRoster = rstr;

      if (cloudUserUid && isFirebaseConfigured()) {
        try {
          const [cAssmts, cAlerts, cRoster] = await Promise.all([
            fetchCloudAssessments(),
            fetchCloudAlerts(),
            fetchCloudRoster(),
          ]);
          if (cAssmts.length > 0) mergedAssessments = cAssmts;
          if (cAlerts.length > 0) mergedAlerts = cAlerts;
          if (cRoster.length > 0) mergedRoster = cRoster;
        } catch {
          // Fallback silently to local SQLite records from sidecar.
        }
      }
      if (!mountedRef.current) return;

      setAssessments(mergedAssessments);
      setAlerts(mergedAlerts);
      setRoster(mergedRoster);

      if (engineClient.getCloudStatus) {
        try {
          const cStat = await engineClient.getCloudStatus();
          setCloudStatus(cStat);
        } catch {
          // Optional in test mocks
        }
      }

      if (engineClient.getModelAnalytics && !analyticsLoadedRef.current) {
        try {
          const mData = await engineClient.getModelAnalytics();
          setModelAnalytics(mData);
          analyticsLoadedRef.current = true;
        } catch {
          // Model analytics optional in test environments
        }
      }

      if (!sessionHydratedRef.current) {
        sessionHydratedRef.current = true;
        try {
          const cur = await engineClient.getCurrentSession();
          if (cur && cur.stage !== "IDLE") {
            setSession(cur);
          }
        } catch {
          // No active session
        }
      }
    } catch (err) {
      if (!mountedRef.current) return;
      if (!healthLoadedRef.current) {
        if (bootRetryTimerRef.current !== null) {
          window.clearTimeout(bootRetryTimerRef.current);
        }
        bootRetryTimerRef.current = window.setTimeout(() => {
          bootRetryTimerRef.current = null;
          if (mountedRef.current) {
            void loadCatalog();
          }
        }, 250);
      } else {
        setActionError(err instanceof Error ? err.message : "Failed to sync engine state");
      }
    }
  }, [engineClient, cloudUserUid]);

  useEffect(() => {
    mountedRef.current = true;
    void loadCatalog();
    const timer = window.setInterval(() => {
      void loadCatalog();
    }, 8000);
    return () => {
      mountedRef.current = false;
      window.clearInterval(timer);
      if (bootRetryTimerRef.current !== null) {
        window.clearTimeout(bootRetryTimerRef.current);
        bootRetryTimerRef.current = null;
      }
    };
  }, [loadCatalog]);

  useEffect(() => {
    const disconnect = engineClient.subscribeTelemetry(
      (frame) => {
        if (!mountedRef.current) return;
        setTelemetry(frame);
        const gMag = frame.gyro_dps ? Math.hypot(...frame.gyro_dps) : null;
        // A lost signal clears its trend, so an old curve never looks live.
        const push = (values: number[], next: number | null) =>
          next == null ? [] : [...values, next].slice(-36);
        setHistory((prev) => ({
          hr: push(prev.hr, frame.vitals.hr_bpm),
          spo2: push(prev.spo2, frame.vitals.spo2_pct),
          temp: push(prev.temp, frame.vitals.skin_temp_c),
          ecg: push(prev.ecg, frame.vitals.ecg_mv),
          gyro: push(prev.gyro ?? [], gMag),
        }));
      },
      () => {
        // Reconnect handled by WebSocket client; health polling reflects state.
      },
    );
    return () => disconnect();
  }, [engineClient]);

  useEffect(() => {
    if (
      !session ||
      session.stage === "IDLE" ||
      session.stage === "RESULT" ||
      session.stage === "ABORTED"
    ) {
      return;
    }

    let cancelled = false;
    const poll = async () => {
      try {
        const cur = await engineClient.getCurrentSession();
        if (!cancelled && mountedRef.current && cur) {
          setSession(cur);
          if (cur.stage === "RESULT") {
            void loadCatalog();
          }
        }
      } catch {
        // Keep current view until next tick
      }
    };

    const id = window.setInterval(() => {
      void poll();
    }, 550);
    return () => {
      cancelled = true;
      window.clearInterval(id);
    };
  }, [engineClient, session?.session_id, session?.stage, loadCatalog]);

  const activeSurgeon = useMemo(() => {
    const targetId = session?.surgeon_id || selectedSurgeonId;
    return surgeons.find((s) => s.surgeon_id === targetId) ?? null;
  }, [surgeons, session?.surgeon_id, selectedSurgeonId]);

  const handleStartScreening = async () => {
    if (!selectedSurgeonId) return;
    setBusy(true);
    setActionError(null);
    sessionHydratedRef.current = true;
    try {
      if (session?.stage === "ABORTED" && engineClient.resetSession) {
        await engineClient.resetSession().catch(() => null);
      }
      const created = await engineClient.startSession(selectedSurgeonId);
      if (!mountedRef.current) return;
      setCheckInModalOpen(false);
      setSession(created);
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Could not create screening session");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleResetSession = async () => {
    setBusy(true);
    setActionError(null);
    try {
      if (engineClient.resetSession) {
        await engineClient.resetSession().catch(() => null);
      }
      if (!mountedRef.current) return;
      setSession(null);
    } catch {
      if (!mountedRef.current) return;
      setSession(null);
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleConsent = async () => {
    if (!session) return;
    setBusy(true);
    setActionError(null);
    try {
      const updated = await engineClient.submitConsent(session.session_id, true);
      if (!mountedRef.current) return;
      setSession(updated);
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to confirm consent");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleAbort = async () => {
    if (!session) {
      setSession(null);
      return;
    }
    setBusy(true);
    setActionError(null);
    try {
      await engineClient.abortSession(session.session_id);
      if (!mountedRef.current) return;
      setSession(null);
      await loadCatalog();
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to abort screening");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleResetResult = () => {
    setSession(null);
    setActionError(null);
    void loadCatalog();
  };

  const handleSwitchMode = async (target: "webcam" | "simulator") => {
    setBusy(true);
    setActionError(null);
    setDismissedCamErr(null);
    const nextCameraMode = target === "webcam" ? "opencv" : "mock";

    try {
      if (engineClient.setRuntimeMode) {
        const nextHealth = await engineClient.setRuntimeMode({
          camera_mode: nextCameraMode,
          persist: true,
        });
        if (!mountedRef.current) return;
        setHealth(nextHealth);
      }
      if (!mountedRef.current) return;
      setLabOpen(target === "simulator");
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to switch sensor mode");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleProfileSelect = async (nextProfile: MockProfile) => {
    setMockProfile(nextProfile);
    try {
      await engineClient.setMockProfile(
        nextProfile,
        c5Explicit ? c5Condition : undefined,
      );
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to apply simulation profile");
    }
  };

  const handleC5Select = async (nextC5: CameraDefect) => {
    setC5Explicit(true);
    setC5Condition(nextC5);
    try {
      await engineClient.setMockProfile(mockProfile, nextC5);
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to apply C5 condition");
    }
  };

  const handleAcknowledgeAlert = async (alertId: string) => {
    setBusy(true);
    setActionError(null);
    const actor = cloudUserEmail || "sup-admin-01";
    try {
      await engineClient.acknowledgeAlert(alertId, actor);
      if (cloudUserUid && isFirebaseConfigured()) {
        try {
          await acknowledgeCloudAlert(alertId, cloudUserEmail ?? cloudUserUid);
        } catch {
          // Local acknowledgment succeeded
        }
      }
      if (!mountedRef.current) return;
      await loadCatalog();
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to acknowledge alert");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleUpsertRoster = async (entry: RosterEntry) => {
    setBusy(true);
    setActionError(null);
    try {
      await engineClient.upsertRosterEntry(entry);
      if (cloudUserUid && isFirebaseConfigured()) {
        try {
          await saveCloudRosterEntry(entry);
        } catch {
          // Sync queued locally
        }
      }
      if (!mountedRef.current) return;
      await loadCatalog();
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to save roster entry");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleDeleteRoster = async (rosterId: string) => {
    setBusy(true);
    setActionError(null);
    try {
      await engineClient.deleteRosterEntry(rosterId);
      if (cloudUserUid && isFirebaseConfigured()) {
        try {
          await deleteCloudRosterEntry(rosterId);
        } catch {
          // Best-effort cloud cleanup
        }
      }
      if (!mountedRef.current) return;
      await loadCatalog();
    } catch (err) {
      if (!mountedRef.current) return;
      setActionError(err instanceof Error ? err.message : "Failed to remove roster entry");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleRefreshCloudStatus = async () => {
    if (!engineClient.getCloudStatus) return;
    setBusy(true);
    setCloudError(null);
    try {
      const s = await engineClient.getCloudStatus();
      if (!mountedRef.current) return;
      setCloudStatus(s);
      await loadCatalog();
    } catch (err) {
      if (!mountedRef.current) return;
      setCloudError(err instanceof Error ? err.message : "Failed to refresh cloud sync status");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleReconnectCloud = async () => {
    if (!engineClient.connectCloud) return;
    setBusy(true);
    setCloudError(null);
    try {
      const s = await engineClient.connectCloud({});
      if (!mountedRef.current) return;
      setCloudStatus(s);
      setHealth((prev) => (prev ? { ...prev, cloud_enabled: s.cloud_enabled } : prev));
    } catch (err) {
      if (!mountedRef.current) return;
      setCloudError(err instanceof Error ? err.message : "Failed to reconnect cloud Firestore sync");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleFlushCloudQueue = async () => {
    setBusy(true);
    setCloudError(null);
    try {
      await engineClient.flushSyncQueue();
      if (!mountedRef.current) return;
      await handleRefreshCloudStatus();
    } catch (err) {
      if (!mountedRef.current) return;
      setCloudError(err instanceof Error ? err.message : "Failed to sync pending assessments");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleImportAdminKey = async () => {
    if (!window.chironDesktop?.importFirebaseAdminKey) return;
    setBusy(true);
    setCloudError(null);
    try {
      const res = await window.chironDesktop.importFirebaseAdminKey();
      if (!mountedRef.current) return;
      if (res && !res.cancelled) {
        await handleRefreshCloudStatus();
      }
    } catch (err) {
      if (!mountedRef.current) return;
      setCloudError(err instanceof Error ? err.message : "Failed to import Firebase Admin key");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const handleClearAdminKey = async () => {
    if (!window.chironDesktop?.clearFirebaseAdminKey) return;
    setBusy(true);
    setCloudError(null);
    try {
      await window.chironDesktop.clearFirebaseAdminKey();
      if (!mountedRef.current) return;
      await handleRefreshCloudStatus();
    } catch (err) {
      if (!mountedRef.current) return;
      setCloudError(err instanceof Error ? err.message : "Failed to unlink Firebase Admin key");
    } finally {
      if (mountedRef.current) setBusy(false);
    }
  };

  const cloudAdminActive = Boolean(health?.cloud_enabled || cloudStatus?.cloud_enabled);
  const cloudLabel = cloudAdminActive
    ? "Cloud Sync Active"
    : cloudUserUid
      ? "Web Auth · Local Mirror"
      : "Offline Local Mirror";
  const cloudTone: "ok" | "warn" = cloudAdminActive ? "ok" : "warn";
  const pendingCount = cloudStatus?.pending_sync_count ?? health?.pending_sync_count ?? 0;

  const openAlertsCount = alerts.filter((a) => !a.acknowledged).length;
  const stageDurSec = session?.stage_duration_sec ?? STAGE_DEFAULT_DURATION[stage] ?? 25;
  const stageElapsedSec = session?.stage_elapsed_sec ?? 0;
  const totalElapsedSec = computeTotalElapsedSec(session);

  const frameUrlFn = useMemo(() => {
    const fn = engineClient.getCameraFrameUrl;
    return fn ? (opts?: { overlay?: boolean; mirror?: boolean; bust?: number }) => fn.call(engineClient, opts) : undefined;
  }, [engineClient]);

  const streamUrlFn = useMemo(() => {
    const fn = engineClient.getCameraStreamUrl;
    return fn ? (opts?: { overlay?: boolean; mirror?: boolean }) => fn.call(engineClient, opts) : undefined;
  }, [engineClient]);

  const operatorName = activeSurgeon?.display_name ?? (session?.surgeon_id || "Screening Station");
  const operatorSpecialty = activeSurgeon?.specialty ?? "clinical";
  const operatorInitials = getSurgeonInitials(operatorName);
  const hasWindowOverlay =
    typeof window !== "undefined" &&
    Boolean(window.chironDesktop) &&
    (health?.platform ? health.platform === "windows" : navigator.userAgent.includes("Windows"));

  return (
    <div className={`app-layout ${hasWindowOverlay ? "has-window-overlay" : ""}`}>
      <aside className="desktop-sidebar" aria-label="Clinical navigation">
        <div className="sidebar-brand">
          <div className="sidebar-brand-mark" aria-hidden="true">
            <IconChironMark width={22} height={22} />
          </div>
          <div className="sidebar-brand-copy">
            <strong>CHIRON</strong>
            <span>Pre-Op Screening</span>
          </div>
        </div>

        <div className="sidebar-operator-card">
          <div className="operator-avatar" aria-hidden="true">
            {operatorInitials}
          </div>
          <div className="operator-copy">
            <strong className="operator-name">{operatorName}</strong>
            <span className="operator-specialty cap">{operatorSpecialty} · Active</span>
          </div>
        </div>

        <nav className="sidebar-nav" aria-label="Workspace switch">
          <button
            type="button"
            className={`sidebar-nav-item ${viewTab === "kiosk" ? "is-active" : ""}`}
            onClick={() => setViewTab("kiosk")}
            title="Pre-Op Kiosk"
          >
            <IconCheckup width={18} height={18} />
            <span className="nav-label">Pre-Op Kiosk</span>
          </button>

          <button
            type="button"
            className={`sidebar-nav-item ${viewTab === "dashboard" ? "is-active" : ""}`}
            onClick={() => setViewTab("dashboard")}
            title="Supervisor Dashboard"
          >
            <IconHospital width={18} height={18} />
            <span className="nav-label">Supervisor Dashboard</span>
            {openAlertsCount > 0 && <span className="nav-badge">{openAlertsCount}</span>}
          </button>

          <button
            type="button"
            className="sidebar-nav-item sidebar-cloud-item"
            onClick={() => {
              setCloudError(null);
              setCloudModalOpen(true);
            }}
            title="Open Cloud Sync & Mirror diagnostics"
          >
            {cloudAdminActive ? <IconCloud width={18} height={18} /> : <IconCloudOff width={18} height={18} />}
            <span className="nav-label">Cloud &amp; Sync</span>
            <span className={`sidebar-sync-tag ${cloudAdminActive ? "is-ok" : "is-warn"}`}>
              <span className="pill-dot" aria-hidden="true" />
              <span>{cloudAdminActive ? "Synced" : `${pendingCount}q`}</span>
            </span>
          </button>
        </nav>

        {isMockCamera && (
          <div className="sidebar-footer">
            <button
              type="button"
              className={`sidebar-lab-toggle ${labOpen ? "is-active" : ""}`}
              title="Toggle Lab Simulator controls"
              onClick={() => {
                if (viewTab !== "kiosk") setViewTab("kiosk");
                setLabOpen((prev) => !prev);
              }}
            >
              <IconMicroscope width={16} height={16} />
              <span className="nav-label">Lab Simulator</span>
              <span className="lab-state-tag">{labOpen ? "On" : "Off"}</span>
            </button>
          </div>
        )}
      </aside>

      <div className="app-main-column">
        <header className="topbar">
          <div className="topbar-left">
            <h1>{viewTab === "kiosk" ? "Pre-Op Readiness" : "Supervisor Command Center"}</h1>
            <div className="breadcrumb-pill" aria-label="Breadcrumb">
              <IconHospital width={13} height={13} />
              <span>Home</span>
              <span aria-hidden="true">›</span>
              <strong>{viewTab === "kiosk" ? "Pre-Op Kiosk" : "Supervisor Dashboard"}</strong>
            </div>
          </div>

          <div className="topbar-controls">
            <div className="mode-switch" role="group" aria-label="Optical input source">
              <button
                type="button"
                className={`mode-btn ${isMockCamera ? "is-active" : ""}`}
                disabled={busy}
                onClick={() => void handleSwitchMode("simulator")}
              >
                <span>Simulator</span>
              </button>
              <button
                type="button"
                className={`mode-btn ${!isMockCamera ? "is-active" : ""}`}
                disabled={busy}
                onClick={() => void handleSwitchMode("webcam")}
              >
                <IconCamera width={14} height={14} />
                <span>Live Webcam</span>
              </button>
            </div>

            <StatusPill
              tone={health ? "ok" : "warn"}
              label={health ? `Engine Connected (${health.mode})` : "Connecting"}
            />

            <StatusPill
              tone={cloudTone}
              label={cloudLabel}
              onClick={() => {
                setCloudError(null);
                setCloudModalOpen(true);
              }}
              title="Inspect cloud sync status, Firebase Admin key, and Supervisor login"
              icon={cloudAdminActive ? <IconCloud width={14} height={14} /> : <IconCloudOff width={14} height={14} />}
            />
          </div>
        </header>

        <div className="workspace-scroll">
          {visibleCamError && (
            <div className="alert-banner is-err" role="alert">
              <span>Webcam error: {visibleCamError}</span>
              <div className="banner-actions">
                <button
                  type="button"
                  className="btn-secondary btn-sm"
                  onClick={() => void handleSwitchMode("webcam")}
                >
                  <IconRefresh width={13} height={13} />
                  <span>Retry</span>
                </button>
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  onClick={() => setDismissedCamErr(visibleCamError)}
                >
                  Dismiss
                </button>
              </div>
            </div>
          )}

          {actionError && (
            <div className="alert-banner is-warn" role="alert">
              <span>{actionError}</span>
              <button type="button" className="btn-ghost btn-sm" onClick={() => setActionError(null)}>
                Dismiss
              </button>
            </div>
          )}

          {viewTab === "kiosk" ? (
            <main className="workspace-kiosk">
              <ScreeningStepper
                stage={stage}
                onSelectStep1={(stage === "IDLE" || stage === "ABORTED") ? () => setCheckInModalOpen(true) : undefined}
              />

              {labOpen && (
                <section className="lab-bar figma-card" aria-label="Lab simulator controls">
                  <div className="lab-bar-title">
                    <span className="badge badge-indigo">Lab Simulator</span>
                    <span className="txt-dim">Synthetic WESAD &amp; C5 harness</span>
                    <div className="lab-quick-pills" role="group" aria-label="Quick scenario presets">
                      {QUICK_SCENARIOS.map((sc) => (
                        <button
                          key={sc.profile}
                          type="button"
                          className={`btn-chip ${mockProfile === sc.profile ? "is-active" : ""}`}
                          onClick={() => void handleProfileSelect(sc.profile)}
                        >
                          {sc.label}
                        </button>
                      ))}
                      <button
                        type="button"
                        className={`btn-chip ${c5Condition !== "none" ? "is-danger-active" : ""}`}
                        aria-pressed={c5Condition !== "none"}
                        onClick={() =>
                          void handleC5Select(c5Condition === "none" ? "dark" : "none")
                        }
                      >
                        Force C5 Fail
                      </button>
                    </div>
                  </div>

                  <div className="lab-bar-controls">
                    <label className="lab-field">
                      <span>Simulation Profile</span>
                      <select
                        aria-label="Simulation Profile"
                        value={mockProfile}
                        onChange={(e) =>
                          void handleProfileSelect(e.target.value as MockProfile)
                        }
                      >
                        <option value="fit">FIT — Normal Baseline</option>
                        <option value="caution_fatigue">CAUTION — Ocular Fatigue</option>
                        <option value="unfit_tremor">UNFIT — Postural Tremor</option>
                        <option value="unfit_vitals">UNFIT — Autonomic Vitals</option>
                        <option value="uncertain">UNCERTAIN — Low Signal Quality</option>
                      </select>
                    </label>

                    <label className="lab-field">
                      <span>C5 Camera Condition</span>
                      <select
                        aria-label="C5 Camera Condition"
                        value={c5Condition}
                        onChange={(e) =>
                          void handleC5Select(e.target.value as CameraDefect)
                        }
                      >
                        <option value="none">Nominal C5 Alignment</option>
                        <option value="dark">Too Dark (Low Luma)</option>
                        <option value="no_face">No Face Detected</option>
                        <option value="tilted">Off-Center / Tilted Pose</option>
                        <option value="high_motion">High Motion Blur</option>
                      </select>
                    </label>

                    <button
                      type="button"
                      className="btn-ghost btn-sm"
                      onClick={() => setLabOpen(false)}
                    >
                      Hide
                    </button>
                  </div>
                </section>
              )}

              {stage === "RESULT" && session?.result ? (
                <div className="kiosk-result-grid">
                  <ScreeningResultView
                    result={session.result}
                    surgeon={activeSurgeon}
                    onReset={handleResetResult}
                    busy={busy}
                  />
                  <div className="workstation-right-col">
                    <CameraViewport
                      telemetry={telemetry}
                      cameraReady={cameraReady}
                      cameraError={cameraError}
                      cameraName={health?.camera_name ?? (isMockCamera ? "Simulated Camera" : "Webcam 0")}
                      cameraMode={cameraMode}
                      visionWarming={Boolean(health?.vision_warming)}
                      getCameraFrameUrl={frameUrlFn}
                      getCameraStreamUrl={streamUrlFn}
                      onRetryWebcam={() => void handleSwitchMode("webcam")}
                      compact
                    />
                  </div>
                </div>
              ) : (
                <div className="kiosk-workstation">
                  <div className="workstation-left-col">
                    {stage === "ABORTED" && (
                      <div className="aborted-banner figma-card" style={{
                        background: "#FEF2F2",
                        border: "1px solid #FCA5A5",
                        color: "#991B1B",
                        borderRadius: "10px",
                        padding: "12px 18px",
                        marginBottom: "12px",
                        display: "flex",
                        alignItems: "center",
                        justifyContent: "space-between"
                      }}>
                        <div>
                          <strong>Screening Incomplete / Aborted</strong>
                          <div style={{ fontSize: "13px", color: "#7F1D1D" }}>
                            Quality gate timed out or session was interrupted. Ready to start a new screening.
                          </div>
                        </div>
                        <button
                          type="button"
                          className="btn-secondary btn-sm"
                          disabled={busy}
                          onClick={() => void handleResetSession()}
                        >
                          Reset Check-In
                        </button>
                      </div>
                    )}

                    {(stage === "IDLE" || stage === "ABORTED") && (
                      <KioskCheckInStrip
                        surgeons={surgeons}
                        selectedSurgeonId={selectedSurgeonId}
                        onSelectSurgeon={setSelectedSurgeonId}
                        onOpenCheckInModal={() => setCheckInModalOpen(true)}
                        onStartScreening={() => void handleStartScreening()}
                        checkInModalOpen={checkInModalOpen}
                        busy={busy}
                      />
                    )}

                    <CameraViewport
                      telemetry={telemetry}
                      cameraReady={cameraReady}
                      cameraError={cameraError}
                      cameraName={health?.camera_name ?? (isMockCamera ? "Simulated Camera" : "Webcam 0")}
                      cameraMode={cameraMode}
                      visionWarming={Boolean(health?.vision_warming)}
                      getCameraFrameUrl={frameUrlFn}
                      getCameraStreamUrl={streamUrlFn}
                      onRetryWebcam={() => void handleSwitchMode("webcam")}
                    />

                    {stage === "QUALITY_GATE" && (
                      <QualityGateView
                        telemetry={telemetry}
                        stageElapsedSec={stageElapsedSec}
                        stageDurationSec={stageDurSec}
                        busy={busy}
                        onAbort={() => void handleAbort()}
                      />
                    )}
                    {stage === "BASELINE" && (
                      <BaselineVitalsView
                        telemetry={telemetry}
                        stageElapsedSec={stageElapsedSec}
                        stageDurationSec={stageDurSec}
                        totalElapsedSec={totalElapsedSec}
                        totalDurationSec={80}
                        busy={busy}
                        onAbort={() => void handleAbort()}
                      />
                    )}
                    {stage === "TREMOR" && (
                      <TremorTestView
                        telemetry={telemetry}
                        stageElapsedSec={stageElapsedSec}
                        stageDurationSec={stageDurSec}
                        totalElapsedSec={totalElapsedSec}
                        totalDurationSec={80}
                        busy={busy}
                        onAbort={() => void handleAbort()}
                      />
                    )}
                    {stage === "ALERTNESS" && (
                      <AlertnessCheckView
                        telemetry={telemetry}
                        stageElapsedSec={stageElapsedSec}
                        stageDurationSec={stageDurSec}
                        totalElapsedSec={totalElapsedSec}
                        totalDurationSec={80}
                        busy={busy}
                        onAbort={() => void handleAbort()}
                      />
                    )}
                  </div>

                  <div className="workstation-right-col">
                    <LiveBiometricSidebar
                      telemetry={telemetry}
                      history={history}
                      cameraMode={cameraMode}
                      stage={stage}
                      fatigueModelLoaded={Boolean(health?.fatigue_model_loaded)}
                      stressModelLoaded={Boolean(health?.stress_model_loaded)}
                    />
                  </div>
                </div>
              )}

              {(stage === "IDLE" || stage === "ABORTED") && checkInModalOpen && (
                <KioskCheckInModal
                  surgeons={surgeons}
                  selectedSurgeonId={selectedSurgeonId}
                  onSelectSurgeon={setSelectedSurgeonId}
                  onStartScreening={() => void handleStartScreening()}
                  onClose={() => setCheckInModalOpen(false)}
                  busy={busy}
                  cameraMode={cameraMode}
                  sensorMode={sensorMode}
                  cameraReady={cameraReady}
                />
              )}
              {stage === "CONSENT" && (
                <KioskConsentView
                  surgeon={activeSurgeon}
                  busy={busy}
                  onConsent={() => void handleConsent()}
                  onAbort={() => void handleAbort()}
                />
              )}
            </main>
          ) : (
            <main className="workspace-dashboard">
              <DashboardSummaryCards assessments={assessments} alerts={alerts} telemetry={telemetry} />

              <div className="dash-toolbar">
                <div className="dash-tabs" role="tablist" aria-label="Supervisor dashboard sections">
                  <button
                    type="button"
                    role="tab"
                    aria-selected={dashTab === "overview"}
                    className={`dash-tab ${dashTab === "overview" ? "is-active" : ""}`}
                    onClick={() => setDashTab("overview")}
                  >
                    Assessments
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={dashTab === "alerts"}
                    className={`dash-tab ${dashTab === "alerts" ? "is-active" : ""}`}
                    onClick={() => setDashTab("alerts")}
                  >
                    Alert Log ({alerts.length})
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={dashTab === "roster"}
                    className={`dash-tab ${dashTab === "roster" ? "is-active" : ""}`}
                    onClick={() => setDashTab("roster")}
                  >
                    On-Call Roster ({roster.length})
                  </button>
                  <button
                    type="button"
                    role="tab"
                    aria-selected={dashTab === "models"}
                    className={`dash-tab ${dashTab === "models" ? "is-active" : ""}`}
                    onClick={() => {
                      setDashTab("models");
                      if (engineClient.getModelAnalytics) {
                        void engineClient.getModelAnalytics().then((d) => setModelAnalytics(d)).catch(() => {});
                      }
                    }}
                  >
                    Model Analytics
                  </button>
                </div>

                <button
                  type="button"
                  className="btn-secondary btn-sm"
                  disabled={busy}
                  onClick={() => void loadCatalog()}
                >
                  <IconRefresh width={14} height={14} />
                  <span>Refresh</span>
                </button>
              </div>

              {dashTab === "overview" && (
                <AssessmentsTableView assessments={assessments} surgeons={surgeons} />
              )}
              {dashTab === "alerts" && (
                <AlertsLogView
                  alerts={alerts}
                  surgeons={surgeons}
                  busy={busy}
                  onAcknowledgeAlert={(id) => void handleAcknowledgeAlert(id)}
                />
              )}
              {dashTab === "roster" && (
                <RosterManagementView
                  roster={roster}
                  surgeons={surgeons}
                  busy={busy}
                  onUpsertRoster={handleUpsertRoster}
                  onDeleteRoster={handleDeleteRoster}
                />
              )}
              {dashTab === "models" && (
                <ModelAnalyticsView
                  fatigueModelLoaded={Boolean(health?.fatigue_model_loaded)}
                  stressModelLoaded={Boolean(health?.stress_model_loaded)}
                  analyticsData={modelAnalytics}
                  onRefresh={() => {
                    if (engineClient.getModelAnalytics) {
                      void engineClient.getModelAnalytics().then((d) => setModelAnalytics(d)).catch(() => {});
                    }
                  }}
                />
              )}
            </main>
          )}
        </div>

        <footer className="app-footer">
          <div className="footer-left">
            <span>
              {health
                ? `Sidecar ready: ${health.mode} mode on ${health.platform}`
                : "Awaiting local sidecar engine..."}
            </span>
            <span className="txt-dim">·</span>
            <span className="mono txt-dim">
              v{health?.version ?? "0.1.0"} · {cameraMode}/{sensorMode}
            </span>
          </div>

          <div className="footer-right">
            {!labOpen && viewTab === "kiosk" && (
              <button
                type="button"
                className="btn-ghost btn-xs"
                onClick={() => setLabOpen(true)}
              >
                Lab Controls
              </button>
            )}
            <button
              type="button"
              className="btn-ghost btn-xs"
              onClick={() => {
                setCloudError(null);
                setCloudModalOpen(true);
              }}
            >
              Cloud &amp; Sync Settings
            </button>
          </div>
        </footer>
      </div>

      <CloudModal
        open={cloudModalOpen}
        onClose={() => {
          setCloudError(null);
          setCloudModalOpen(false);
        }}
        cloudStatus={cloudStatus}
        cloudAdminEnabled={cloudAdminActive}
        cloudUserEmail={cloudUserEmail}
        cloudUserUid={cloudUserUid}
        webProjectId={getFirebaseWebProjectId()}
        firebaseWebReady={isFirebaseConfigured()}
        busy={busy}
        actionError={cloudError}
        onRefreshStatus={() => void handleRefreshCloudStatus()}
        onReconnect={() => void handleReconnectCloud()}
        onFlushQueue={() => void handleFlushCloudQueue()}
        onImportAdminKey={() => void handleImportAdminKey()}
        onClearAdminKey={() => void handleClearAdminKey()}
        onSignIn={async (email, password) => {
          await signInWithEmail(email, password);
        }}
        onSignOut={async () => {
          await signOutFirebase();
        }}
      />
    </div>
  );
}
