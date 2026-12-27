export type ReadinessState = "FIT" | "CAUTION" | "UNFIT";

export type SignalStatus = "OK" | "WARN" | "FAIL" | "UNCERTAIN" | "MISSING";

export type AssessmentStage =
  | "IDLE"
  | "CONSENT"
  | "QUALITY_GATE"
  | "BASELINE"
  | "TREMOR"
  | "ALERTNESS"
  | "RESULT"
  | "ABORTED";

export type MockProfile =
  | "fit"
  | "caution_fatigue"
  | "unfit_tremor"
  | "unfit_vitals"
  | "uncertain";

export type CameraDefect = "none" | "dark" | "no_face" | "tilted" | "high_motion";

export interface EngineHealth {
  status: string;
  version: string;
  mode: string;
  sensor_mode?: "mock" | "hardware" | string;
  sensor_error?: string | null;
  sensors_health?: Record<string, boolean>;
  camera_mode?: "mock" | "opencv" | "picamera2" | "auto" | string;
  camera_name?: string;
  camera_index?: number;
  camera_ready?: boolean;
  camera_error?: string | null;
  vision_warming?: boolean;
  vision_ready?: boolean;
  platform: string;
  pending_sync_count: number;
  cloud_enabled?: boolean;
  cloud_project_id?: string | null;
  cloud_status?: "admin_firestore" | "offline_mirror" | string;
  cloud_error?: string | null;
  fatigue_model_loaded?: boolean;
  stress_model_loaded?: boolean;
}

export interface CloudDiagnosticStatus {
  cloud_enabled: boolean;
  status: "admin_firestore" | "offline_mirror" | string;
  project_id: string | null;
  credentials_configured: boolean;
  credentials_path_exists: boolean;
  emulator_active: boolean;
  last_error: string | null;
  pending_sync_count: number;
  db_path?: string;
}

export interface VitalsReading {
  // null means "not measured": show "--", never a substitute number.
  hr_bpm: number | null;
  spo2_pct: number | null;
  skin_temp_c: number | null;
  ecg_mv: number | null;
  ecg_hrv_ms?: number | null;
  timestamp_utc: string;
}

export interface QualityGateStatus {
  passed: boolean;
  face_detected: boolean;
  luma: number;
  yaw_deg: number;
  pitch_deg: number;
  roll_deg: number;
  motion_px: number;
  guidance_messages: string[];
}

export interface TelemetryFrame {
  session_id: string | null;
  stage: AssessmentStage;
  session_elapsed_sec?: number;
  stage_elapsed_sec?: number;
  stage_duration_sec?: number;
  vitals: VitalsReading;
  gyro_dps: [number, number, number] | null;
  accel_g?: [number, number, number] | null;
  quality_gate: QualityGateStatus;
  mock_profile: MockProfile;
  ear?: number | null;
  mar?: number | null;
  perclos_pct?: number | null;
  head_pitch_deg?: number | null;
  hand_detected?: boolean | null;
  rppg_hr_bpm?: number | null;
  camera_mode?: string;
  camera_ready?: boolean;
  sensor_mode?: string;
  leads_status?: string;
  timestamp_utc: string;
}

export interface SignalVerdict {
  signal_name: string;
  status: SignalStatus;
  score: number;
  reasons: string[];
  metrics: Record<string, number>;
}

export interface AssessmentResult {
  session_id: string;
  surgeon_id: string;
  readiness: ReadinessState;
  composite_score: number;
  verdicts: SignalVerdict[];
  reasons: string[];
  retest_recommended_sec: number | null;
  replacement_surgeon_id: string | null;
  replacement_surgeon_name?: string | null;
  created_at_utc: string;
}

export interface AssessmentSession {
  session_id: string;
  surgeon_id: string;
  stage: AssessmentStage;
  consent_accepted: boolean;
  started_at_utc: string;
  elapsed_sec: number;
  stage_elapsed_sec?: number;
  stage_duration_sec?: number;
  mock_profile: MockProfile;
  result?: AssessmentResult | null;
}

export interface SurgeonProfile {
  surgeon_id: string;
  display_name: string;
  specialty: string;
  role: "surgeon" | "supervisor" | "admin" | string;
  email: string;
  fcm_tokens: string[];
}

export interface RosterEntry {
  roster_id: string;
  surgeon_id: string;
  display_name: string;
  specialty: string;
  shift_start_utc: string;
  shift_end_utc: string;
  available: boolean;
}

export interface AlertRecord {
  alert_id: string;
  session_id: string;
  surgeon_id: string;
  readiness: ReadinessState;
  reasons: string[];
  replacement_surgeon_id: string | null;
  replacement_surgeon_name?: string | null;
  acknowledged: boolean;
  acknowledged_by?: string | null;
  acknowledged_at_utc?: string | null;
  fcm_dispatched: boolean;
  email_dispatched: boolean;
  created_at_utc: string;
}

export interface ModelMetricData {
  accuracy: number;
  recall?: number;
  precision?: number;
  f1: number;
  fnr: number;
  specificity?: number;
  macro_recall?: number;
  macro_precision?: number;
  macro_f1?: number;
}

export interface ModelCvFold {
  fold: string;
  accuracy: number;
  f1: number;
}

export interface ModelFeatureContribution {
  name: string;
  importance: number;
  category: string;
}

export interface ModelModalityContribution {
  modality: string;
  weight: number;
  biomarkers?: string;
}

export interface ModelLosoSubject {
  subject_id: string;
  accuracy: number;
}

export interface ModelFigureItem {
  id: string;
  title: string;
  url: string;
}

export interface ModelReportItem {
  name: string;
  path: string;
}

export interface ModelAnalyticsSummary {
  fatigue_model: {
    name: string;
    loaded: boolean;
    architecture: string;
    dataset: string;
    cv_strategy: string;
    metrics: ModelMetricData;
    folds: ModelCvFold[];
    features: ModelFeatureContribution[];
  };
  stress_model: {
    name: string;
    loaded: boolean;
    architecture: string;
    dataset: string;
    cv_strategy: string;
    metrics: ModelMetricData;
    modalities: ModelModalityContribution[];
    loso_subjects: ModelLosoSubject[];
  };
  figures: ModelFigureItem[];
  reports: ModelReportItem[];
}

declare global {
  interface Window {
    chironDesktop?: {
      getRuntimeInfo: () => Promise<{
        platform: string;
        arch: string;
        isPackaged: boolean;
        isKiosk: boolean;
        engineRunning: boolean;
        userDataDir?: string;
        recentLogs?: string[];
      }>;
      restartEngine: () => Promise<{ engineRunning: boolean }>;
      toggleKiosk: () => Promise<{ isKiosk: boolean }>;
      getCloudSetupInfo?: () => Promise<{
        userDataDir: string;
        credentialsConfigured: boolean;
        credentialsPath: string | null;
        projectId: string | null;
      }>;
      importFirebaseAdminKey?: () => Promise<{
        ok: boolean;
        cancelled?: boolean;
        projectId?: string | null;
        credentialsPath?: string;
        error?: string;
      }>;
      clearFirebaseAdminKey?: () => Promise<{ ok: boolean; error?: string }>;
    };
  }
}
