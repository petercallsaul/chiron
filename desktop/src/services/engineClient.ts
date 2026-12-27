import type {
  AlertRecord,
  AssessmentResult,
  AssessmentSession,
  CameraDefect,
  CloudDiagnosticStatus,
  EngineHealth,
  MockProfile,
  ModelAnalyticsSummary,
  RosterEntry,
  SurgeonProfile,
  TelemetryFrame,
} from "../types/chiron";

export interface EngineClient {
  getHealth: () => Promise<EngineHealth>;
  setRuntimeMode?: (opts: {
    camera_mode: "mock" | "opencv" | "picamera2" | "auto";
    sensor_mode?: "mock" | "hardware";
    camera_index?: number;
    persist?: boolean;
  }) => Promise<EngineHealth>;
  getCloudStatus?: () => Promise<CloudDiagnosticStatus>;
  connectCloud?: (opts?: {
    credentials_path?: string;
    project_id?: string;
    disconnect?: boolean;
  }) => Promise<CloudDiagnosticStatus & { flushed?: number }>;
  getCameraFrameUrl?: (opts?: { overlay?: boolean; mirror?: boolean; bust?: number }) => string;
  getCameraStreamUrl?: (opts?: { overlay?: boolean; mirror?: boolean }) => string;
  getCurrentSession: () => Promise<AssessmentSession | null>;
  startSession: (surgeonId: string, timeScale?: number) => Promise<AssessmentSession>;
  submitConsent: (sessionId: string, accepted: boolean) => Promise<AssessmentSession>;
  abortSession: (sessionId: string) => Promise<AssessmentSession>;
  resetSession?: () => Promise<{ status: string; message: string }>;
  setMockProfile: (
    profile: MockProfile,
    cameraDefect?: CameraDefect
  ) => Promise<{ profile: MockProfile; camera_defect: CameraDefect }>;
  listAssessments: (limit?: number) => Promise<AssessmentResult[]>;
  listAlerts: (limit?: number) => Promise<AlertRecord[]>;
  acknowledgeAlert: (
    alertId: string,
    acknowledgedBy: string
  ) => Promise<{ acknowledged: boolean; alert_id: string }>;
  listRoster: () => Promise<RosterEntry[]>;
  upsertRosterEntry: (entry: RosterEntry) => Promise<RosterEntry>;
  deleteRosterEntry: (rosterId: string) => Promise<{ deleted: boolean; roster_id: string }>;
  listSurgeons: () => Promise<SurgeonProfile[]>;
  getModelAnalytics?: () => Promise<ModelAnalyticsSummary>;
  flushSyncQueue: () => Promise<{
    flushed: number;
    pending_sync_count: number;
    cloud_enabled: boolean;
    cloud_error?: string | null;
  }>;
  subscribeTelemetry: (
    onFrame: (frame: TelemetryFrame) => void,
    onError?: () => void
  ) => () => void;
}

export class HttpEngineClient implements EngineClient {
  private readonly baseUrl: string;
  private readonly wsUrl: string;

  constructor(baseUrl = "http://127.0.0.1:8765") {
    this.baseUrl = baseUrl;
    this.wsUrl = baseUrl.replace(/^http/, "ws");
  }

  public async getHealth(): Promise<EngineHealth> {
    const res = await fetch(`${this.baseUrl}/api/v1/health`);
    if (!res.ok) throw new Error(`Health check failed: ${res.status}`);
    return (await res.json()) as EngineHealth;
  }

  public async setRuntimeMode(opts: {
    camera_mode: "mock" | "opencv" | "picamera2" | "auto";
    sensor_mode?: "mock" | "hardware";
    camera_index?: number;
    persist?: boolean;
  }): Promise<EngineHealth> {
    const res = await fetch(`${this.baseUrl}/api/v1/mode`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(opts),
    });
    if (!res.ok) {
      const msg = await res.text().catch(() => String(res.status));
      throw new Error(`Runtime mode switch failed (${res.status}): ${msg}`);
    }
    return (await res.json()) as EngineHealth;
  }

  public async getCloudStatus(): Promise<CloudDiagnosticStatus> {
    const res = await fetch(`${this.baseUrl}/api/v1/cloud/status`);
    if (!res.ok) throw new Error(`Cloud status check failed: ${res.status}`);
    return (await res.json()) as CloudDiagnosticStatus;
  }

  public async connectCloud(opts?: {
    credentials_path?: string;
    project_id?: string;
    disconnect?: boolean;
  }): Promise<CloudDiagnosticStatus & { flushed?: number }> {
    const res = await fetch(`${this.baseUrl}/api/v1/cloud/connect`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(opts ?? {}),
    });
    if (!res.ok) {
      const msg = await res.text().catch(() => String(res.status));
      throw new Error(`Cloud connect failed (${res.status}): ${msg}`);
    }
    return (await res.json()) as CloudDiagnosticStatus & { flushed?: number };
  }

  public getCameraFrameUrl(opts?: { overlay?: boolean; mirror?: boolean; bust?: number }): string {
    const overlay = opts?.overlay === false ? "0" : "1";
    const mirror = opts?.mirror === false ? "0" : "1";
    const bust = opts?.bust ?? Date.now();
    return `${this.baseUrl}/api/v1/camera/frame.jpg?overlay=${overlay}&mirror=${mirror}&t=${bust}`;
  }

  public getCameraStreamUrl(opts?: { overlay?: boolean; mirror?: boolean }): string {
    const overlay = opts?.overlay === false ? "0" : "1";
    const mirror = opts?.mirror === false ? "0" : "1";
    return `${this.baseUrl}/api/v1/camera/stream.mjpg?overlay=${overlay}&mirror=${mirror}`;
  }

  public async getCurrentSession(): Promise<AssessmentSession | null> {
    const res = await fetch(`${this.baseUrl}/api/v1/session/current`);
    if (!res.ok) throw new Error(`Current session check failed: ${res.status}`);
    return (await res.json()) as AssessmentSession | null;
  }

  public async startSession(surgeonId: string, timeScale = 1.0): Promise<AssessmentSession> {
    const res = await fetch(`${this.baseUrl}/api/v1/session/start`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ surgeon_id: surgeonId, time_scale: timeScale }),
    });
    if (!res.ok) throw new Error(`Session start failed: ${res.status}`);
    return (await res.json()) as AssessmentSession;
  }

  public async submitConsent(sessionId: string, accepted: boolean): Promise<AssessmentSession> {
    const res = await fetch(`${this.baseUrl}/api/v1/session/consent`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId, accepted }),
    });
    if (!res.ok) throw new Error(`Consent submission failed: ${res.status}`);
    return (await res.json()) as AssessmentSession;
  }

  public async abortSession(sessionId: string): Promise<AssessmentSession> {
    const res = await fetch(`${this.baseUrl}/api/v1/session/abort`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ session_id: sessionId }),
    });
    if (!res.ok) throw new Error(`Abort failed: ${res.status}`);
    return (await res.json()) as AssessmentSession;
  }

  public async resetSession(): Promise<{ status: string; message: string }> {
    const res = await fetch(`${this.baseUrl}/api/v1/session/reset`, {
      method: "POST",
    });
    if (!res.ok) throw new Error(`Reset failed: ${res.status}`);
    return (await res.json()) as { status: string; message: string };
  }

  public async setMockProfile(
    profile: MockProfile,
    cameraDefect?: CameraDefect
  ): Promise<{ profile: MockProfile; camera_defect: CameraDefect }> {
    const res = await fetch(`${this.baseUrl}/api/v1/mock/profile`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ profile, camera_defect: cameraDefect }),
    });
    if (!res.ok) throw new Error(`Mock profile switch failed: ${res.status}`);
    return (await res.json()) as { profile: MockProfile; camera_defect: CameraDefect };
  }

  public async listAssessments(limit = 50): Promise<AssessmentResult[]> {
    const res = await fetch(`${this.baseUrl}/api/v1/assessments?limit=${limit}`);
    if (!res.ok) throw new Error(`List assessments failed: ${res.status}`);
    return (await res.json()) as AssessmentResult[];
  }

  public async listAlerts(limit = 50): Promise<AlertRecord[]> {
    const res = await fetch(`${this.baseUrl}/api/v1/alerts?limit=${limit}`);
    if (!res.ok) throw new Error(`List alerts failed: ${res.status}`);
    return (await res.json()) as AlertRecord[];
  }

  public async acknowledgeAlert(
    alertId: string,
    acknowledgedBy: string
  ): Promise<{ acknowledged: boolean; alert_id: string }> {
    const res = await fetch(`${this.baseUrl}/api/v1/alerts/${alertId}/acknowledge`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ acknowledged_by: acknowledgedBy }),
    });
    if (!res.ok) throw new Error(`Acknowledge alert failed: ${res.status}`);
    return (await res.json()) as { acknowledged: boolean; alert_id: string };
  }

  public async listRoster(): Promise<RosterEntry[]> {
    const res = await fetch(`${this.baseUrl}/api/v1/roster`);
    if (!res.ok) throw new Error(`List roster failed: ${res.status}`);
    return (await res.json()) as RosterEntry[];
  }

  public async upsertRosterEntry(entry: RosterEntry): Promise<RosterEntry> {
    const res = await fetch(`${this.baseUrl}/api/v1/roster`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(entry),
    });
    if (!res.ok) throw new Error(`Save roster entry failed: ${res.status}`);
    return (await res.json()) as RosterEntry;
  }

  public async deleteRosterEntry(
    rosterId: string
  ): Promise<{ deleted: boolean; roster_id: string }> {
    const res = await fetch(`${this.baseUrl}/api/v1/roster/${rosterId}`, {
      method: "DELETE",
    });
    if (!res.ok) throw new Error(`Delete roster entry failed: ${res.status}`);
    return (await res.json()) as { deleted: boolean; roster_id: string };
  }

  public async listSurgeons(): Promise<SurgeonProfile[]> {
    const res = await fetch(`${this.baseUrl}/api/v1/surgeons`);
    if (!res.ok) throw new Error(`List surgeons failed: ${res.status}`);
    return (await res.json()) as SurgeonProfile[];
  }

  public async getModelAnalytics(): Promise<ModelAnalyticsSummary> {
    const res = await fetch(`${this.baseUrl}/api/v1/models/analytics`);
    if (!res.ok) throw new Error(`Load model analytics failed: ${res.status}`);
    return (await res.json()) as ModelAnalyticsSummary;
  }

  public async flushSyncQueue(): Promise<{
    flushed: number;
    pending_sync_count: number;
    cloud_enabled: boolean;
  }> {
    const res = await fetch(`${this.baseUrl}/api/v1/sync/flush`, { method: "POST" });
    if (!res.ok) throw new Error(`Sync flush failed: ${res.status}`);
    return (await res.json()) as {
      flushed: number;
      pending_sync_count: number;
      cloud_enabled: boolean;
    };
  }

  public subscribeTelemetry(
    onFrame: (frame: TelemetryFrame) => void,
    onError?: () => void
  ): () => void {
    let closed = false;
    let ws: WebSocket | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let retryAttempt = 0;
    const baseDelayMs = 1000;
    const maxDelayMs = 15000;

    const scheduleRetry = () => {
      if (closed || retryTimer !== null) return;
      const expDelay = Math.min(maxDelayMs, baseDelayMs * Math.pow(1.5, retryAttempt));
      const jitter = expDelay * (0.8 + Math.random() * 0.4);
      retryAttempt++;
      retryTimer = setTimeout(() => {
        retryTimer = null;
        if (!closed) {
          connect();
        }
      }, Math.round(jitter));
    };

    const connect = () => {
      if (closed) return;
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close();
        }
        ws = null;
      }
      try {
        ws = new WebSocket(`${this.wsUrl}/ws/telemetry`);
      } catch {
        scheduleRetry();
        return;
      }

      ws.onopen = () => {
        if (closed) {
          ws?.close();
          return;
        }
        retryAttempt = 0;
      };
      ws.onmessage = (event) => {
        if (closed) return;
        try {
          onFrame(JSON.parse(String(event.data)) as TelemetryFrame);
        } catch {
          onError?.();
        }
      };
      ws.onerror = () => {
        if (!closed) {
          onError?.();
        }
      };
      ws.onclose = () => {
        if (!closed) {
          scheduleRetry();
        }
      };
    };

    connect();

    return () => {
      closed = true;
      if (retryTimer !== null) {
        clearTimeout(retryTimer);
        retryTimer = null;
      }
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        if (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING) {
          ws.close();
        }
        ws = null;
      }
    };
  }
}
