import assert from "node:assert/strict";
import test from "node:test";
import alertNotifier from "../src/alertNotifier.js";

const { buildAlertNotification, pickReplacementFromRoster } = alertNotifier;

test("buildAlertNotification deduplicates supervisor FCM tokens and emails", () => {
  const notif = buildAlertNotification(
    {
      alert_id: "alert-123",
      session_id: "sess-999",
      surgeon_id: "surgeon-demo-01",
      readiness: "UNFIT",
      reasons: ["SpO2 89.0% < 92.0%", "6.5 Hz hand tremor exceeded limit"],
      replacement_surgeon_id: "surg-cardiac-02",
      replacement_surgeon_name: "Dr. Nadia Hassan",
    },
    [
      {
        surgeon_id: "sup-1",
        email: "chief@hospital.org",
        fcm_tokens: ["tok-a", "tok-b"],
      },
      {
        surgeon_id: "sup-2",
        email: "chief@hospital.org",
        fcm_tokens: ["tok-b", "tok-c"],
      },
    ]
  );

  assert.equal(notif.title, "CHIRON ALERT: surgeon-demo-01 screened UNFIT");
  assert.match(notif.body, /Dr\. Nadia Hassan/);
  assert.deepEqual(notif.fcmTokens, ["tok-a", "tok-b", "tok-c"]);
  assert.deepEqual(notif.supervisorEmails, ["chief@hospital.org"]);
  assert.equal(notif.dataPayload.readiness, "UNFIT");
});

test("pickReplacementFromRoster excludes unfit surgeon and prioritizes specialty", () => {
  const picked = pickReplacementFromRoster(
    [
      { roster_id: "r1", surgeon_id: "s1", specialty: "cardiac", available: true },
      { roster_id: "r2", surgeon_id: "s2", specialty: "neuro", available: true },
      { roster_id: "r3", surgeon_id: "s3", specialty: "cardiac", available: false },
      { roster_id: "r4", surgeon_id: "s4", specialty: "cardiac", available: true },
    ],
    "s1",
    "cardiac"
  );
  assert.equal(picked?.surgeon_id, "s4");
});
