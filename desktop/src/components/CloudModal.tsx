import { useEffect, useState, type FormEvent } from "react";
import type { CloudDiagnosticStatus } from "../types/chiron";
import { IconCloud, IconCloudOff, IconClose, IconKey, IconMedicalShield, IconRefresh } from "./Icons";

export function CloudModal({
  open,
  onClose,
  cloudStatus,
  cloudAdminEnabled,
  cloudUserEmail,
  cloudUserUid,
  webProjectId,
  firebaseWebReady,
  busy,
  actionError,
  onRefreshStatus,
  onReconnect,
  onFlushQueue,
  onImportAdminKey,
  onClearAdminKey,
  onSignIn,
  onSignOut,
}: {
  open: boolean;
  onClose: () => void;
  cloudStatus: CloudDiagnosticStatus | null;
  cloudAdminEnabled: boolean;
  cloudUserEmail: string | null;
  cloudUserUid: string | null;
  webProjectId: string | null;
  firebaseWebReady: boolean;
  busy: boolean;
  actionError?: string | null;
  onRefreshStatus: () => void;
  onReconnect: () => void;
  onFlushQueue: () => void;
  onImportAdminKey?: () => void;
  onClearAdminKey?: () => void;
  onSignIn: (email: string, password: string) => Promise<void>;
  onSignOut: () => Promise<void>;
}) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (ev: KeyboardEvent) => {
      if (ev.key === "Escape") {
        onClose();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [open, onClose]);

  if (!open) return null;

  const handleAuthSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setLocalError(null);
    try {
      await onSignIn(email, password);
      setPassword("");
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "Firebase sign-in failed");
    }
  };

  const hasDesktopBridge = Boolean(window.chironDesktop?.importFirebaseAdminKey);
  const projectDisplay = cloudStatus?.project_id || webProjectId || "Not configured";

  return (
    <div
      className="modal-backdrop"
      role="dialog"
      aria-modal="true"
      aria-labelledby="cloud-modal-title"
      onClick={onClose}
    >
      <div className="modal-card modal-panel cloud-modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-header card-dashed-head">
          <div className="panel-title-row">
            <span className={`modal-icon-badge ${cloudAdminEnabled ? "is-ok" : "is-warn"}`}>
              {cloudAdminEnabled ? (
                <IconCloud width={20} height={20} />
              ) : (
                <IconCloudOff width={20} height={20} />
              )}
            </span>
            <div>
              <h2 id="cloud-modal-title">Cloud Sync &amp; Offline Local Mirror</h2>
              <p className="panel-subtitle">
                Why Chiron shows &quot;Offline Local Mirror&quot; &amp; how to enable live Firestore sync
              </p>
            </div>
          </div>
          <button
            type="button"
            className="btn-icon"
            onClick={onClose}
            aria-label="Close modal"
          >
            <IconClose width={18} height={18} />
          </button>
        </div>

        <div className="cloud-callout">
          <strong>What &quot;Offline Local Mirror&quot; means:</strong> Every screening is saved safely in local
          SQLite (<code>chiron_local.db</code>) and queued in <code>OfflineSyncQueue</code>. Packaged installers
          intentionally exclude <code>manus-firebase-adminsdk.json</code> and <code>.env</code> so private keys
          are never baked into desktop executables.
        </div>

        <div className="cloud-grid">
          <section className="cloud-card">
            <div className="cloud-card-head">
              <h3>1. Sidecar Admin Sync (Kiosk → Firestore)</h3>
              <span className={`badge ${cloudAdminEnabled ? "badge-ok" : "badge-warn"}`}>
                {cloudAdminEnabled ? "Connected" : "Offline Mirror"}
              </span>
            </div>

            <div className="cloud-kv">
              <span>Firebase Project</span>
              <code>{projectDisplay}</code>
            </div>
            <div className="cloud-kv">
              <span>Pending Queue</span>
              <code>{cloudStatus?.pending_sync_count ?? 0} assessment(s)</code>
            </div>
            {cloudStatus?.last_error && (
              <div className="cloud-diag-block">
                <span className="cloud-diag-label">Diagnostics</span>
                <code className="cloud-diag-text">{cloudStatus.last_error}</code>
              </div>
            )}
            {actionError && (
              <div className="inline-err" role="alert">
                {actionError}
              </div>
            )}

            <div className="cloud-actions">
              {hasDesktopBridge && onImportAdminKey ? (
                <button
                  type="button"
                  className="btn-primary btn-sm"
                  disabled={busy}
                  onClick={onImportAdminKey}
                >
                  <IconKey width={14} height={14} />
                  <span>{cloudAdminEnabled ? "Replace Admin JSON" : "Link Admin Service Key..."}</span>
                </button>
              ) : (
                <p className="cloud-hint">
                  Place <code>manus-firebase-adminsdk.json</code> in your user data directory or set{" "}
                  <code>GOOGLE_APPLICATION_CREDENTIALS</code>, then click Reconnect.
                </p>
              )}
              <button
                type="button"
                className="btn-secondary btn-sm"
                disabled={busy}
                onClick={onReconnect}
              >
                <IconRefresh width={14} height={14} />
                <span>Reconnect</span>
              </button>
              <button
                type="button"
                className="btn-secondary btn-sm"
                disabled={busy || !cloudAdminEnabled}
                onClick={onFlushQueue}
              >
                <span>Sync Pending ({cloudStatus?.pending_sync_count ?? 0})</span>
              </button>
              {hasDesktopBridge && cloudAdminEnabled && onClearAdminKey && (
                <button
                  type="button"
                  className="btn-ghost btn-sm"
                  disabled={busy}
                  onClick={onClearAdminKey}
                >
                  Unlink Key
                </button>
              )}
              <button
                type="button"
                className="btn-ghost btn-sm"
                disabled={busy}
                onClick={onRefreshStatus}
              >
                Refresh Status
              </button>
            </div>
          </section>

          <section className="cloud-card">
            <div className="cloud-card-head">
              <h3>2. Supervisor Web Auth (Read / Acknowledge)</h3>
              <span className={`badge ${cloudUserUid ? "badge-ok" : "badge-idle"}`}>
                {cloudUserUid ? "Signed In" : firebaseWebReady ? "Ready" : "Not Configured"}
              </span>
            </div>

            {!firebaseWebReady ? (
              <p className="cloud-hint">
                Web SDK environment keys (<code>VITE_FIREBASE_API_KEY</code>) were not compiled into this build.
                Local SQLite + Sidecar Admin Sync remain unaffected.
              </p>
            ) : cloudUserUid ? (
              <div className="cloud-signed-in">
                <div className="cloud-kv">
                  <span>Supervisor</span>
                  <code>{cloudUserEmail ?? cloudUserUid}</code>
                </div>
                {!cloudAdminEnabled && (
                  <p className="cloud-hint txt-warn">
                    Note: Web Auth reads cloud alerts, but local kiosk screenings still stay local until a Sidecar Admin key is linked on the left.
                  </p>
                )}
                <div className="cloud-actions">
                  <button
                    type="button"
                    className="btn-secondary btn-sm"
                    disabled={busy}
                    onClick={() => void onSignOut()}
                  >
                    Sign Out
                  </button>
                </div>
              </div>
            ) : (
              <form className="cloud-auth-form" onSubmit={(e) => void handleAuthSubmit(e)}>
                <label className="field-block">
                  <span>Supervisor Email</span>
                  <input
                    type="email"
                    required
                    value={email}
                    onChange={(e) => setEmail(e.target.value)}
                    placeholder="supervisor@hospital.org"
                  />
                </label>
                <label className="field-block">
                  <span>Password</span>
                  <input
                    type="password"
                    required
                    value={password}
                    onChange={(e) => setPassword(e.target.value)}
                    placeholder="••••••••"
                  />
                </label>
                {localError && <div className="inline-err">{localError}</div>}
                <button type="submit" className="btn-primary btn-sm" disabled={busy}>
                  <IconMedicalShield width={14} height={14} />
                  <span>Sign In for Cloud Dashboard</span>
                </button>
              </form>
            )}
          </section>
        </div>
      </div>
    </div>
  );
}
