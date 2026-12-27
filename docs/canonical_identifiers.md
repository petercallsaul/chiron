# Canonical Identifiers Registry (`chiron`)

> **Rule:** Every module, Worker task payload, Python DTO, TypeScript interface, YAML key, Firestore collection, and API route MUST use the exact canonical spellings below. Update this file whenever a new public symbol is introduced.

---

## 1. Python Packages & Modules (`src/chiron/`)

| Module Path | Responsibility |
| :--- | :--- |
| `chiron.core.schemas` | Pydantic DTOs and enums shared across engine, API, and cloud sync |
| `chiron.core.config_loader` | Strict loader/validator for `chiron_thresholds.yaml`, `hardware_pins.yaml`, `calibration_offsets.json` |
| `chiron.core.sync_queue` | Local SQLite offline persistence queue (`OfflineSyncQueue`) |
| `chiron.sensors.interfaces` | `SensorInterface` abstract base class |
| `chiron.sensors.i2c_bus` | `I2CBus`, `SMBusI2CBus`, `BaseI2CSensorDriver`, `SensorIOError` |
| `chiron.sensors.mock_sensors` | `MockSensorSuite` deterministic sensor simulator |
| `chiron.sensors.mpu6050` | `MPU6050Driver` (`0x68` I2C1) |
| `chiron.sensors.max30102` | `MAX30102Driver` (`0x57` I2C1) & `estimate_hr_spo2` |
| `chiron.sensors.ads1115_ecg` | `ADS1115ECGDriver` (`0x48` I2C1, AD8232 `3.3V` analog ECG) |
| `chiron.sensors.max30205` | `MAX30205Driver` (`0x49` I2C1) |
| `chiron.sensors.manager` | `SensorSuiteManager` (unified hardware/mock orchestrator) |
| `chiron.sensors.calibration` | `CalibrationReport`, `calibrate_scalar_offsets`, `calibrate_gyro_accel_bias`, `run_calibration_session` |
| `chiron.core.logging_utils` | `configure_logging`, `AssessmentLogger` |
| `chiron.camera.interfaces` | `CameraInterface` abstract base class |
| `chiron.camera.mock_camera` | `MockCamera` synthetic frame generator |
| `chiron.camera.opencv_camera` | `CameraIOError`, `OpenCVCamera` (Windows & Pi 4 USB webcam) |
| `chiron.camera.picamera2_driver` | `PiCamera2Driver` (Raspberry Pi CSI camera) |
| `chiron.camera.manager` | `CameraManager` (`mock` / `opencv` / `picamera2` / `auto`) |
| `chiron.camera.quality_gate` | C5 quality gate (`evaluate_quality_gate`, `estimate_frame_motion_px`) |
| `chiron.camera.face_metrics` | C1–C3 extractor (`FaceLandmarkResult`, `FaceMeshBackend`, `MediaPipeFaceMeshBackend`, `compute_eye_aspect_ratio`, `compute_mouth_aspect_ratio`, `compute_head_pose_and_chin_ratio`, `EyeAlertnessTracker`, `FaceAlertnessPipeline` with `process_frame`, `analyze_frames`) |
| `chiron.camera.hands_tremor` | C4 MediaPipe Hands tremor energy (`HandLandmarkResult`, `HandLandmarkerBackend`, `MediaPipeHandsBackend`, `extract_normalized_hand_point`, `HandsTremorTracker`, `HandsTremorPipeline`, `generate_mock_hand_landmarks`) |
| `chiron.camera.rppg` | C6 POS/CHROM contactless HR cross-check (`RPPGResult`, `extract_forehead_roi`, `compute_pos_rppg_signal`, `compute_chrom_rppg_signal`, `estimate_hr_from_rppg_signal`, `evaluate_rppg_cross_check`, `generate_synthetic_face_rppg_sequence`) |
| `chiron.ml.tremor_fft` | 4–12 Hz FFT bandpower & cross-check (`compute_fft_band_power`, `compute_gyro_tremor_power`, `evaluate_tremor_cross_check`) |
| `chiron.ml.evaluation` | Shared CV metrics & report generator (`ClassificationEvaluationReport`, `evaluate_classification_metrics`, `render_evaluation_markdown`) |
| `chiron.ml.fatigue_pipeline` | UTA-RLDD offline extractor & CV trainer (`FATIGUE_FEATURE_COLUMNS`, `parse_uta_rldd_video_label`, `iter_uta_rldd_videos`, `extract_features_from_frame_iter`, `extract_uta_rldd_video_features`, `train_fatigue_classifier`, `eye_features_to_vector`) |
| `chiron.ml.fatigue_inference` | Pi fatigue classifier wrapper (`FatiguePrediction`, `FatigueClassifier`) |
| `chiron.ml.stress_pipeline` | WESAD wrist extractor & LOSO trainer (`STRESS_FEATURE_COLUMNS`, `extract_stress_window_features`, `load_wesad_subject_features`, `load_wesad_dataset`, `train_stress_classifier`) |
| `chiron.ml.stress_inference` | Pi binary stress classifier wrapper (`StressPrediction`, `StressClassifier`) |
| `chiron.fusion.fusion_engine` | Deterministic rule-based fusion (`evaluate_fatigue_verdict`, `evaluate_stress_verdict`, `evaluate_vitals_verdict`, `evaluate_tremor_verdict`, `fuse_screening_signals`) |
| `chiron.fusion.response_policy` | Policy actions (`CloudSyncSink`, `PolicyOutcome`, `select_replacement_surgeon`, `apply_response_policy`) |
| `chiron.cloud.firebase_client` | Offline-first SQLite mirror + Firestore sync client (`FirebaseClient`) |
| `chiron.api.screening_runner` | Async `<= 90 s` protocol orchestrator (`mock_eye_features_for_profile`, `evaluate_live_quality_gate`, `run_screening_session`) |
| `chiron.api.server` | FastAPI + WebSocket sidecar (`create_app`) |

---

## 2. Core Python Classes, Enums & DTOs

### Enums (`chiron.core.schemas`)
- `ReadinessState`: `"FIT" | "CAUTION" | "UNFIT"`
- `SignalStatus`: `"OK" | "WARN" | "FAIL" | "UNCERTAIN" | "MISSING"`
- `SensorType`: `"MPU6050" | "MAX30102" | "ADS1115_ECG" | "MAX30205"`
- `AssessmentStage`: `"IDLE" | "CONSENT" | "QUALITY_GATE" | "BASELINE" | "TREMOR" | "ALERTNESS" | "RESULT" | "ABORTED"`
- `MockProfile`: `"fit" | "caution_fatigue" | "unfit_tremor" | "unfit_vitals" | "uncertain"`
- `CameraDefect`: `"none" | "dark" | "no_face" | "tilted" | "high_motion"`

### Models (`chiron.core.schemas`)
- `SensorSample` (`sensor_type`, `timestamp_utc`, `values: dict[str, float]`, `quality_ok: bool`, `source: str`)
- `VitalsReading` (`hr_bpm`, `spo2_pct`, `skin_temp_c`, `ecg_mv`, `ecg_hrv_ms`, `timestamp_utc`)
- `QualityGateStatus` (`passed`, `face_detected`, `luma`, `yaw_deg`, `pitch_deg`, `roll_deg`, `motion_px`, `guidance_messages: list[str]`)
- `EyeAlertnessFeatures` (`ear`, `blink_rate_bpm`, `perclos_pct`, `mar`, `yawn_count`, `head_pitch_deg`, `chin_nose_ratio`)
- `TremorResult` (`gyro_band_power`, `camera_band_energy`, `dominant_freq_hz`, `disagreement_delta`, `status: SignalStatus`, `retest_required: bool`)
- `SignalVerdict` (`signal_name`, `status: SignalStatus`, `score: float`, `reasons: list[str]`, `metrics: dict[str, float]`)
- `AssessmentResult` (`session_id`, `surgeon_id`, `readiness: ReadinessState`, `composite_score: float`, `verdicts: list[SignalVerdict]`, `reasons: list[str]`, `retest_recommended_sec: int | None`, `replacement_surgeon_id: str | None`, `replacement_surgeon_name: str | None`, `created_at_utc: datetime`)
- `AssessmentSession` (`session_id`, `surgeon_id`, `stage: AssessmentStage`, `consent_accepted: bool`, `started_at_utc`, `elapsed_sec`, `stage_elapsed_sec`, `stage_duration_sec`, `mock_profile: MockProfile`, `quality_gate: QualityGateStatus | None`, `result: AssessmentResult | None`)
- `TelemetryFrame` (`session_id`, `stage`, `session_elapsed_sec`, `stage_elapsed_sec`, `stage_duration_sec`, `vitals`, `gyro_dps`, `quality_gate`, `mock_profile`, `timestamp_utc`)
- `SurgeonProfile` (`surgeon_id`, `display_name`, `specialty`, `role`, `email`, `fcm_tokens: list[str]`)
- `RosterEntry` (`roster_id`, `surgeon_id`, `display_name`, `specialty`, `shift_start_utc`, `shift_end_utc`, `available`)
- `AlertRecord` (`alert_id`, `session_id`, `surgeon_id`, `readiness: ReadinessState`, `reasons: list[str]`, `replacement_surgeon_id: str | None`, `replacement_surgeon_name: str | None`, `acknowledged: bool`, `acknowledged_by: str | None`, `acknowledged_at_utc: datetime | None`, `fcm_dispatched: bool`, `email_dispatched: bool`, `created_at_utc: datetime`)
- `PolicyOutcome` (`result: AssessmentResult`, `alert: AlertRecord | None`, `rest_message: str | None`, `logged: bool`, `synced_to_cloud: bool`)

### Config & Persistence
- `ChironThresholdsConfig` (`load_thresholds_config`)
- `HardwarePinsConfig` (`load_hardware_pins_config`)
- `CalibrationOffsets` (`load_calibration_offsets`, `save_calibration_offsets`)
- `ConfigError`
- `OfflineSyncQueue` (`enqueue_assessment`, `list_pending`, `mark_synced`, `count_pending`)

### Hardware Interfaces & Mocks
- `SensorInterface` (`name`, `sensor_type`, `is_mock`, `connect`, `disconnect`, `read_sample`, `health_check`)
- `SensorIOError`, `I2CBus`, `SMBusI2CBus`, `BaseI2CSensorDriver`
- `MPU6050Driver`, `MAX30102Driver`, `ADS1115ECGDriver`, `MAX30205Driver`, `SensorSuiteManager`
- `estimate_hr_spo2`, `CalibrationReport`, `calibrate_scalar_offsets`, `calibrate_gyro_accel_bias`, `run_calibration_session`
- `configure_logging`, `AssessmentLogger`
- `CameraInterface` (`name`, `is_mock`, `open`, `close`, `read_frame`, `health_check`)
- `CameraFrame` (`frame_rgb`, `width`, `height`, `timestamp_utc`, `luma_mean`, `metadata`)
- `CameraDefect` (`"none" | "dark" | "no_face" | "tilted" | "high_motion"`)
- `MockSensorSuite` (`drivers`, `connect_all`, `disconnect_all`, `set_profile`, `get_profile`, `read_vitals`, `read_imu_window`, `apply_calibration`)
- `MockCamera` (`set_defect`, `get_defect`, `read_frame`)
- `CameraIOError`, `OpenCVCamera`, `PiCamera2Driver`, `CameraManager`
- `evaluate_quality_gate`, `estimate_frame_motion_px`
- `FaceLandmarkResult`, `FaceMeshBackend`, `MediaPipeFaceMeshBackend`, `compute_eye_aspect_ratio`, `compute_mouth_aspect_ratio`, `compute_head_pose_and_chin_ratio`, `EyeAlertnessTracker`, `FaceAlertnessPipeline`
- `HandLandmarkResult`, `HandLandmarkerBackend`, `MediaPipeHandsBackend`, `extract_normalized_hand_point`, `HandsTremorTracker`, `HandsTremorPipeline`, `generate_mock_hand_landmarks`
- `compute_fft_band_power`, `compute_gyro_tremor_power`, `evaluate_tremor_cross_check`
- `ClassificationEvaluationReport`, `evaluate_classification_metrics`, `render_evaluation_markdown`
- `FATIGUE_FEATURE_COLUMNS`, `eye_features_to_vector`, `parse_uta_rldd_video_label`, `iter_uta_rldd_videos`, `extract_features_from_frame_iter`, `extract_uta_rldd_video_features`, `train_fatigue_classifier`, `FatiguePrediction`, `FatigueClassifier`
- `STRESS_FEATURE_COLUMNS`, `extract_stress_window_features`, `load_wesad_subject_features`, `load_wesad_dataset`, `train_stress_classifier`, `StressPrediction`, `StressClassifier`

---

## 3. Configuration Keys (`config/chiron_thresholds.yaml`)

Top-level keys:
- `schema_version`
- `assessment`: `max_duration_sec`, `consent_timeout_sec`, `baseline_sec`, `tremor_sec`, `alertness_sec`, `retest_cooldown_sec`, `sampling_rates_hz`
- `quality_gate`: `min_luma`, `max_luma`, `max_yaw_deg`, `max_pitch_deg`, `max_roll_deg`, `max_motion_px`, `min_face_confidence`
- `eye_alertness`: `ear_closed_threshold`, `perclos_caution_pct`, `perclos_unfit_pct`, `mar_yawn_threshold`, `yawn_min_duration_sec`, `yawns_caution_count`, `yawns_unfit_count`, `head_droop_pitch_deg`, `chin_nose_ratio_min`
- `vitals`: `hr_min_bpm`, `hr_caution_high_bpm`, `hr_max_bpm`, `spo2_min_pct`, `spo2_unfit_pct`, `skin_temp_min_c`, `skin_temp_caution_high_c`, `skin_temp_max_c`
- `stress`: `hrv_caution_ms`, `hrv_unfit_ms`, `classifier_caution_prob`, `classifier_unfit_prob`
- `tremor`: `band_hz`, `gyro_power_caution`, `gyro_power_unfit`, `camera_energy_caution`, `camera_energy_unfit`, `cross_check_margin`
- `rppg`: `enabled`, `method`, `cross_check_margin_bpm`
- `fusion`: `weights`, `caution_score_threshold`, `unfit_score_threshold`, `max_uncertain_before_caution`, `hard_unfit_on_critical_vitals`

---

## 4. Local Sidecar API (`127.0.0.1:8765`)

- `GET /api/v1/health` -> `{ status, version, mode, sensor_mode, camera_mode, camera_name, camera_ready, camera_error, sensor_error, fatigue_model_loaded, stress_model_loaded, pending_sync_count, cloud_enabled, cloud_project_id, cloud_last_error }`
- `POST /api/v1/mode` -> switches `camera_mode` (`"mock" | "opencv" | "picamera2" | "auto"`) and/or `sensor_mode` (`"mock" | "hardware"`) and optionally persists `runtime_prefs.json`
- `GET /api/v1/camera/frame.jpg` -> annotated C5 quality-gate & facial/hand landmark JPEG preview
- `GET /api/v1/cloud/status` -> Firestore Admin sync diagnostics and local queue count
- `POST /api/v1/cloud/connect` -> validates/connects (or disconnects) Firebase Admin credentials and triggers bi-directional sync
- `GET /api/v1/config` -> serialized `ChironThresholdsConfig`
- `GET /api/v1/session/current` -> active or completed `AssessmentSession | null`
- `POST /api/v1/session/start` -> starts `AssessmentSession` (`surgeon_id`, `time_scale`, `auto_advance`)
- `POST /api/v1/session/consent` -> records consent & starts `run_screening_session`
- `POST /api/v1/session/abort` -> aborts active session
- `POST /api/v1/mock/profile` -> switches `MockProfile` & optional `CameraDefect` for testing
- `GET /api/v1/assessments` -> lists persisted `AssessmentResult` history
- `GET /api/v1/alerts` -> lists `AlertRecord` supervisor escalations
- `POST /api/v1/alerts/{alert_id}/acknowledge` -> marks an alert acknowledged
- `GET /api/v1/roster` -> lists `RosterEntry` on-call shifts
- `POST /api/v1/roster` -> creates or updates a `RosterEntry`
- `DELETE /api/v1/roster/{roster_id}` -> deletes a `RosterEntry`
- `GET /api/v1/surgeons` -> lists `SurgeonProfile` directory
- `POST /api/v1/sync/flush` -> flushes `OfflineSyncQueue` assessments to Firestore
- `WS /ws/telemetry` -> streams JSON `TelemetryFrame` snapshots

---

## 5. Firestore Collections, Rules & Cloud Functions (`firebase/`)

- `surgeons` (doc id: `surgeon_id`, fields: `surgeon_id`, `display_name`, `specialty`, `role`, `email`, `fcm_tokens`)
- `assessments` (doc id: `session_id`, fields matching `AssessmentResult`)
- `alerts` (doc id: `alert_id`, fields matching `AlertRecord`, optional server `notified_at_utc`)
- `on_call_roster` (doc id: `roster_id`, fields matching `RosterEntry`)
- `calibrations` (doc id: `calibration_id`, fields: `calibration_id`, `schema_version`, `device_id`, `calibrated_at_utc`, `reference_device`, `offsets`)
- Security rules & indexes: `firebase/firestore.rules`, `firebase/firestore.indexes.json`, `firebase/firebase.json`
- Cloud Function trigger (`firebase/functions/index.js`): `onChironUnfitAlertCreated` (`alerts/{alertId}` onCreate -> FCM multicast + optional SMTP email via `buildAlertNotification`, `pickReplacementFromRoster` in `firebase/functions/src/alertNotifier.js`)

---

## 6. Electron IPC & React Views (`desktop/`)

### Electron Preload Bridge (`window.chironDesktop`)
- `getRuntimeInfo()` -> IPC `chiron:get-runtime-info`
- `restartEngine()` -> IPC `chiron:restart-engine`
- `toggleKiosk()` -> IPC `chiron:toggle-kiosk`
- `getCloudSetupInfo()` -> IPC `chiron:get-cloud-setup-info`
- `importFirebaseAdminKey()` -> IPC `chiron:import-firebase-key`
- `clearFirebaseAdminKey()` -> IPC `chiron:clear-firebase-key`

### React Services & Views
- `EngineClient`, `HttpEngineClient` (`desktop/src/services/engineClient.ts`)
- Conditional Firebase Web SDK v11 helpers (`desktop/src/services/firebaseClient.ts`): `isFirebaseConfigured`, `getFirebaseWebProjectId`, `subscribeFirebaseAuthState`, `signInWithEmail`, `signOutFirebase`, `fetchCloudAssessments`, `fetchCloudAlerts`, `fetchCloudRoster`, `saveCloudRosterEntry`, `acknowledgeCloudAlert`
- Top-level shell modes: `"kiosk"` | `"dashboard"`
- Status & Telemetry views (`desktop/src/components/StatusShell.tsx`, `desktop/src/components/CloudModal.tsx`): `StatusPill`, `ProgressRing`, `Sparkline`, `CameraViewport`, `CloudModal`
- Kiosk views (`desktop/src/components/KioskViews.tsx`): `ScreeningStepper`, `LiveBiometricSidebar`, `KioskConsentView`, `QualityGateView`, `BaselineVitalsView`, `TremorTestView`, `AlertnessCheckView`, `ScreeningResultView`
- Dashboard views (`desktop/src/components/DashboardViews.tsx`): `CommandDashboardView`, `RosterManagementView`, `AlertLogView`

---

## 7. Operational Scripts & Automation (`scripts/`)

- `scripts/verify_hardware.py`: Hardware bus probe (`EXPECTED_I2C_ADDRESSES`, `HardwareVerificationResult`, `get_smbus`, `scan_i2c_bus`, `check_camera_available`, `verify_all_hardware`, `build_arg_parser`)
- `scripts/run_sidecar.py`: CLI sidecar entrypoint (`build_arg_parser`, `main`)
- `scripts/setup_raspberry_pi.sh`: Production Raspberry Pi OS provisioning (APT packages, udev permissions, `chiron-sidecar.service` systemd unit)
- `scripts/run_scenarios.py`: Clinical input/output verification runner (`ScenarioResult`, `SCENARIO_CONFIGS`, `execute_scenario`, `run_all_scenarios`, `_run_offline_mock_suite`)
- `scripts/generate_evidence_reports.py`: Automated report generator producing all 6 validation reports in `docs/reports/` (`REPORT_FILENAMES`, `generate_all_reports`)
