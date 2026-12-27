import type { FirebaseApp } from "firebase/app";
import type { Auth, User } from "firebase/auth";
import type { Firestore } from "firebase/firestore/lite";
import type { AlertRecord, AssessmentResult, RosterEntry } from "../types/chiron";

interface FirebaseConfigEnv {
  apiKey?: string;
  authDomain?: string;
  projectId?: string;
  storageBucket?: string;
  messagingSenderId?: string;
  appId?: string;
}

export interface CloudConnectionState {
  configured: boolean;
  userEmail: string | null;
  userUid: string | null;
}

function readFirebaseEnv(): FirebaseConfigEnv | null {
  const apiKey = import.meta.env.VITE_FIREBASE_API_KEY?.trim();
  const projectId = import.meta.env.VITE_FIREBASE_PROJECT_ID?.trim();
  if (!apiKey || !projectId) {
    return null;
  }
  return {
    apiKey,
    authDomain: import.meta.env.VITE_FIREBASE_AUTH_DOMAIN?.trim(),
    projectId,
    storageBucket: import.meta.env.VITE_FIREBASE_STORAGE_BUCKET?.trim(),
    messagingSenderId: import.meta.env.VITE_FIREBASE_MESSAGING_SENDER_ID?.trim(),
    appId: import.meta.env.VITE_FIREBASE_APP_ID?.trim(),
  };
}

let cachedApp: FirebaseApp | null = null;
let cachedDb: Firestore | null = null;
let cachedAuth: Auth | null = null;

export function isFirebaseConfigured(): boolean {
  return readFirebaseEnv() !== null;
}

export function getFirebaseWebProjectId(): string | null {
  return readFirebaseEnv()?.projectId ?? null;
}

async function ensureInitialized(): Promise<{ app: FirebaseApp; db: Firestore; auth: Auth } | null> {
  const cfg = readFirebaseEnv();
  if (!cfg) {
    return null;
  }
  if (cachedApp && cachedDb && cachedAuth) {
    return { app: cachedApp, db: cachedDb, auth: cachedAuth };
  }
  const [{ initializeApp, getApps }, { getFirestore }, { getAuth }] = await Promise.all([
    import("firebase/app"),
    import("firebase/firestore/lite"),
    import("firebase/auth"),
  ]);
  const existing = getApps();
  cachedApp = existing.length > 0 ? existing[0] : initializeApp(cfg);
  cachedDb = getFirestore(cachedApp);
  cachedAuth = getAuth(cachedApp);
  return { app: cachedApp, db: cachedDb, auth: cachedAuth };
}

export async function signInWithEmail(email: string, password: string): Promise<User | null> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx) return null;
    const { signInWithEmailAndPassword } = await import("firebase/auth");
    const cred = await signInWithEmailAndPassword(ctx.auth, email, password);
    return cred.user;
  } catch (err) {
    throw err instanceof Error ? err : new Error(String(err));
  }
}

export async function signOutFirebase(): Promise<void> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx) return;
    const { signOut } = await import("firebase/auth");
    await signOut(ctx.auth);
  } catch {
    // Offline / auth cleanup safe fallback
  }
}

export function subscribeFirebaseAuthState(
  onUserChange: (user: { email: string | null; uid: string } | null) => void
): () => void {
  let cancelled = false;
  let unsubscribeAuth: (() => void) | null = null;

  void ensureInitialized()
    .then(async (ctx) => {
      if (cancelled || !ctx) return;
      const { onAuthStateChanged } = await import("firebase/auth");
      if (cancelled) return;
      const unsub = onAuthStateChanged(ctx.auth, (user) => {
        if (!cancelled) {
          onUserChange(user ? { email: user.email, uid: user.uid } : null);
        }
      });
      if (cancelled) {
        unsub();
      } else {
        unsubscribeAuth = unsub;
      }
    })
    .catch(() => {
      // Offline fallback: Firebase web SDK not initialized
    });

  return () => {
    cancelled = true;
    unsubscribeAuth?.();
  };
}

export async function fetchCloudAssessments(maxItems = 50): Promise<AssessmentResult[]> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx || !ctx.auth.currentUser) return [];
    const { collection, getDocs, limit, orderBy, query } = await import("firebase/firestore/lite");
    const q = query(
      collection(ctx.db, "assessments"),
      orderBy("created_at_utc", "desc"),
      limit(maxItems)
    );
    const snap = await getDocs(q);
    return snap.docs.map((d) => d.data() as AssessmentResult);
  } catch {
    return [];
  }
}

export async function fetchCloudAlerts(maxItems = 50): Promise<AlertRecord[]> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx || !ctx.auth.currentUser) return [];
    const { collection, getDocs, limit, orderBy, query } = await import("firebase/firestore/lite");
    const q = query(
      collection(ctx.db, "alerts"),
      orderBy("created_at_utc", "desc"),
      limit(maxItems)
    );
    const snap = await getDocs(q);
    return snap.docs.map((d) => d.data() as AlertRecord);
  } catch {
    return [];
  }
}

export async function fetchCloudRoster(): Promise<RosterEntry[]> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx || !ctx.auth.currentUser) return [];
    const { collection, getDocs, orderBy, query } = await import("firebase/firestore/lite");
    const q = query(collection(ctx.db, "on_call_roster"), orderBy("shift_start_utc", "desc"));
    const snap = await getDocs(q);
    return snap.docs.map((d) => d.data() as RosterEntry);
  } catch {
    return [];
  }
}

export async function saveCloudRosterEntry(entry: RosterEntry): Promise<void> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx || !ctx.auth.currentUser) return;
    const { doc, setDoc } = await import("firebase/firestore/lite");
    await setDoc(doc(ctx.db, "on_call_roster", entry.roster_id), entry, { merge: true });
  } catch {
    // Queued locally in sidecar SQLite
  }
}

export async function deleteCloudRosterEntry(rosterId: string): Promise<void> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx || !ctx.auth.currentUser) return;
    const { deleteDoc, doc } = await import("firebase/firestore/lite");
    await deleteDoc(doc(ctx.db, "on_call_roster", rosterId));
  } catch {
    // Best-effort remote deletion
  }
}

export async function acknowledgeCloudAlert(alertId: string, uid: string): Promise<void> {
  try {
    const ctx = await ensureInitialized();
    if (!ctx || !ctx.auth.currentUser) return;
    const { doc, updateDoc } = await import("firebase/firestore/lite");
    await updateDoc(doc(ctx.db, "alerts", alertId), {
      acknowledged: true,
      acknowledged_by: uid,
      acknowledged_at_utc: new Date().toISOString(),
    });
  } catch {
    // Local SQLite acknowledgement succeeded
  }
}
