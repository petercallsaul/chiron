# Chiron Milestone 5 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use `superpowers:executing-plans` with `superpowers:test-driven-development`, `firebase-firestore` (`firestore-rules-author` subagent), `firebase-auth-basics`, and `vercel:react-best-practices`.

**Goal:** Build the deterministic multi-signal fusion engine, 4-part response policy, Firebase cloud + local offline store, Cloud Functions supervisor alerting, full <= 90 s screening lifecycle in the FastAPI sidecar, and complete interactive React Kiosk & Supervisor Command Dashboard.

**Architecture:** Separate ML/sensor verdicts (`fatigue`, `stress`, `vitals`, `tremor`) feed a transparent, threshold-driven rule engine (`chiron.fusion.fusion_engine`) reading exclusively from `config/chiron_thresholds.yaml`. `chiron.fusion.response_policy` logs every decision, schedules timed rest re-tests for `CAUTION`, dispatches alerts (FCM/email trigger docs) and picks available specialties from `on_call_roster` for `UNFIT`. `chiron.cloud.firebase_client` writes through SQLite offline mirror (`chiron_local.db`) and optional `firebase-admin` Firestore without requiring live Firebase credentials to test or run offline. `firebase/firestore.rules` is authored by `firestore-rules-author` and `firebase/functions/` provides the Cloud Function trigger.

**Tech Stack:** Python 3.11, FastAPI/WebSocket, Pydantic v2, SQLite3, Firebase Firestore/Functions/Auth (`firebase-admin` optional, Firebase v11 modular Web SDK conditional), React 18, TypeScript, Vite, Vitest.

## Global Constraints

- Single source of truth for all thresholds: `config/chiron_thresholds.yaml`.
- Missing or `UNCERTAIN` signals MUST be flagged explicitly in `reasons` and block `FIT` when `uncertain_or_missing_count >= max_uncertain_before_caution`.
- Assessment protocol fits inside `<= 90 s` (`30 s` baseline + `20 s` tremor + `30 s` alertness + C5 gate).
- Zero raw video storage; zero hardcoded secrets or live Firebase credentials committed.
- Author `firebase/firestore.rules` strictly via `firestore-rules-author` subagent.
- Mobbin MCP `search_screens` reported Windows JSON hook error `jsonhook__soc-gate_PreToolUse_0_0`; no Mobbin screens cited from memory.

---

### Task M5.1: Canonical Schemas, Fusion Engine & Response Policy (`chiron.fusion.*`)

**Files:**
- Modify: `src/chiron/core/schemas.py`
- Create: `src/chiron/fusion/__init__.py`, `src/chiron/fusion/fusion_engine.py`, `src/chiron/fusion/response_policy.py`
- Test: `tests/unit/test_fusion_engine.py`, `tests/unit/test_response_policy.py`
- Docs: `docs/modules/fusion_and_policy.md`

### Task M5.2: Offline Mirror + Firebase Cloud Sync & Cloud Functions (`chiron.cloud.*` & `firebase/`)

**Files:**
- Create: `src/chiron/cloud/__init__.py`, `src/chiron/cloud/firebase_client.py`
- Create (via `firestore-rules-author` subagent): `firebase/firestore.rules`
- Create: `firebase/firebase.json`, `firebase/firestore.indexes.json`, `firebase/functions/package.json`, `firebase/functions/tsconfig.json`, `firebase/functions/src/index.ts`, `firebase/functions/test/alerts.test.mjs`
- Test: `tests/unit/test_firebase_client.py`
- Docs: `docs/modules/cloud_and_firebase.md`

### Task M5.3: Full <= 90 s Screening Engine & Dashboard API (`src/chiron/api/server.py`)

**Files:**
- Modify: `src/chiron/api/server.py`
- Test: `tests/integration/test_api_server.py`, `tests/integration/test_screening_flow.py`

### Task M5.4: Complete Desktop React Kiosk & Supervisor Dashboard (`desktop/src/`)

**Files:**
- Modify: `desktop/package.json`, `desktop/src/types/chiron.ts`, `desktop/src/services/engineClient.ts`, `desktop/src/App.tsx`, `desktop/src/App.test.tsx`, `desktop/src/styles/theme.css`
- Create: `desktop/src/services/firebaseClient.ts`, `desktop/src/components/KioskViews.tsx`, `desktop/src/components/DashboardViews.tsx`
- Docs: `docs/modules/dashboard_ui.md`, `docs/canonical_identifiers.md`
