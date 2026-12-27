# Chiron Module Guide: Cloud Sync, Firebase Backend & Security Rules (`chiron.cloud` & `firebase/`)

> **Audience:** High-school STEM capstone presentation & science-fair defense  
> **Scope:** Offline-first Python sync client (`src/chiron/cloud/firebase_client.py`), Firebase Cloud Functions (`firebase/functions/`), composite indexes (`firebase/firestore.indexes.json`), and Firestore Security Rules (`firebase/firestore.rules`).

---

## 1. What This Module Does

Hospital operating suites sometimes lose Wi-Fi, yet screening results and supervisor alerts must never disappear. Chiron uses an **offline-first dual storage architecture**:

1. **Local SQLite Store + Sync Queue (`OfflineSyncQueue` & `FirebaseClient`):** Every screening (`assessments_store`), alert (`alerts_store`), on-call shift (`on_call_roster_store`), surgeon directory entry (`surgeons_store`), and calibration snapshot (`calibrations_store`) is committed immediately to local SQLite (`chiron_local.db`).
2. **Optional Cloud Firestore Sync:** Whenever `GOOGLE_APPLICATION_CREDENTIALS` or `FIRESTORE_EMULATOR_HOST` is configured, `FirebaseClient` replicates documents to Cloud Firestore (`assessments`, `alerts`, `on_call_roster`, `surgeons`, `calibrations`) and drains backlog items via `flush_sync_queue()`.
3. **Serverless Supervisor Escalation (`onChironUnfitAlertCreated`):** When a new document appears in `alerts/{alertId}` with `readiness == "UNFIT"`, the Firebase Cloud Function queries supervisors/admins in `surgeons`, builds a privacy-safe message (`buildAlertNotification()`), dispatches Firebase Cloud Messaging (FCM) multicast notifications plus optional SMTP email, and updates `fcm_dispatched`, `email_dispatched`, and `notified_at_utc`.
4. **Prototype Firestore Security Rules (`firebase/firestore.rules`):** Enforces authentication (`request.auth != null`), role-based access control (RBAC), immutable clinical audit trails, strict field schemas, and bounded payload sizes.

---

## 2. Privacy & Security Design

- **Zero raw biometrics or video in Firestore:** `assessments` and `alerts` store only numeric summary verdicts, composite scores, timestamps, reasons, and replacement IDs — never camera frames or raw continuous waveforms.
- **No secrets in source control:** `.env` files and service-account JSON keys stay ignored in `.gitignore`; `.env.example` documents safe placeholders only.
- **Role separation in `firestore.rules`:**
  - `assessments/{sessionId}` and `calibrations/{calibrationId}` are **create-only immutable audit records** (`allow update, delete: if false;`).
  - `alerts/{alertId}` starts with `acknowledged == false` and allows supervisors/admins to perform **only** a one-way acknowledgement update (`acknowledged`, `acknowledged_by`, `acknowledged_at_utc`).
  - `on_call_roster/{rosterId}` is readable by authenticated clinical staff for replacement lookup, but writable only by supervisors/admins.
  - **Prototype Notice:** The current `firestore.rules` is a well-tested prototype checked against the local Firestore Emulator (`firebase emulators:exec`); before any hospital production rollout, it should undergo end-to-end Firebase Emulator security unit tests and full enterprise auditing.

---

## 3. Data Flow & Failure Handling

```
ScreeningResultView / Sidecar
   ├─> OfflineSyncQueue (SQLite pending queue)
   ├─> Local SQLite mirror tables (always succeeds offline)
   └─> Cloud Firestore (only when credentials/emulator configured)
          └─> onChironUnfitAlertCreated (alerts/{alertId} trigger)
                 └─> FCM Multicast + Optional SMTP Email -> supervisors
```

If Wi-Fi drops mid-shift, `OfflineSyncQueue.count_pending()` rises cleanly above `0`, the React dashboard displays **"Local Offline Mirror"**, and pressing **"Flush Sync Queue"** (or automatic reconnection sync) uploads queued assessments once connectivity returns.

---

## 4. How It Is Tested

- `tests/unit/test_firebase_client.py`: Tests offline persistence, SQLite mirror CRUD, fake Firestore replication, alert acknowledgement, and `flush_sync_queue()` draining queued assessments when cloud sync reconnects.
- Live Firestore synchronization check: Verified active connection to `chiron-preop-stem-2026-3474b` with `cloud_enabled: True`, streaming live `on_call_roster` (3 shifts) and `surgeons` (5 profiles including linked supervisor Auth user).
- `firebase/functions/test/alertNotifier.test.mjs`: Runs Node's built-in test runner (`node --test`) against `buildAlertNotification()` and `pickReplacementFromRoster()`, checking FCM token deduplication, specialty prioritization, and privacy safety.
- Local Firestore Rules compilation check: Verified `firebase/firestore.rules` compiles without syntax errors inside `firebase emulators:exec --only firestore`.

---

## 5. Likely Judge Questions & Answers

**Q: Does Chiron fail if the operating room loses Internet access during screening?**  
*A:* No. Every assessment and alert is written synchronously to local SQLite first (`chiron_local.db`), and `OfflineSyncQueue` tracks unsynced `session_id` records until Firestore becomes reachable again.

**Q: Could a standard surgeon delete an `UNFIT` alert or alter their past screening score in Firestore?**  
*A:* No. In `firebase/firestore.rules`, `assessments` disallows all client `update` and `delete` operations, and `alerts` blocks deletion (`allow delete: if false`) while restricting updates strictly to supervisor/admin acknowledgement transitions (`acknowledged: false -> true`).

**Q: How does supervisor notification protect surgeon privacy?**  
*A:* `buildAlertNotification()` sends only the surgeon ID, readiness status (`UNFIT`), short rule reasons, and suggested replacement ID/name — zero images, video, or raw ECG/PPG waveforms ever leave the kiosk.
