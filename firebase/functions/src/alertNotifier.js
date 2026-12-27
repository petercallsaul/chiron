"use strict";

/**
 * Build a privacy-safe supervisor notification payload from an AlertRecord document.
 * Raw video or biometric waveforms are never included in FCM/email payloads.
 */
function buildAlertNotification(alertDoc, supervisors = []) {
  const alertId = String(alertDoc.alert_id || alertDoc.session_id || "unknown-alert");
  const surgeonId = String(alertDoc.surgeon_id || "unknown-surgeon");
  const readiness = String(alertDoc.readiness || "UNFIT");
  const reasons = Array.isArray(alertDoc.reasons) ? alertDoc.reasons.slice(0, 6) : [];
  const replacement =
    alertDoc.replacement_surgeon_name ||
    alertDoc.replacement_surgeon_id ||
    "No available replacement found in roster";

  const title = `CHIRON ALERT: ${surgeonId} screened ${readiness}`;
  const reasonSummary = reasons.length > 0 ? reasons.join(" | ") : "Threshold breach";
  const body = `Reasons: ${reasonSummary}. Suggested replacement: ${replacement}.`;

  const fcmTokens = [];
  const supervisorEmails = [];
  for (const sup of supervisors) {
    if (Array.isArray(sup.fcm_tokens)) {
      for (const token of sup.fcm_tokens) {
        if (typeof token === "string" && token.trim().length > 0) {
          fcmTokens.push(token.trim());
        }
      }
    }
    if (typeof sup.email === "string" && sup.email.includes("@")) {
      supervisorEmails.push(sup.email.trim());
    }
  }

  return {
    alertId,
    title,
    body,
    dataPayload: {
      alert_id: alertId,
      session_id: String(alertDoc.session_id || ""),
      surgeon_id: surgeonId,
      readiness,
      replacement_surgeon_id: String(alertDoc.replacement_surgeon_id || ""),
    },
    fcmTokens: [...new Set(fcmTokens)],
    supervisorEmails: [...new Set(supervisorEmails)],
  };
}

/**
 * Select the most suitable available replacement from on_call_roster docs.
 */
function pickReplacementFromRoster(rosterDocs, excludedSurgeonId, preferredSpecialty) {
  const candidates = rosterDocs.filter(
    (entry) => entry && entry.available === true && entry.surgeon_id !== excludedSurgeonId
  );
  if (candidates.length === 0) {
    return null;
  }
  if (preferredSpecialty) {
    const specLower = String(preferredSpecialty).trim().toLowerCase();
    const matched = candidates.find(
      (entry) => String(entry.specialty || "").trim().toLowerCase() === specLower
    );
    if (matched) {
      return matched;
    }
  }
  return candidates[0];
}

module.exports = {
  buildAlertNotification,
  pickReplacementFromRoster,
};
