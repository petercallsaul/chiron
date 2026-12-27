"use strict";

const { onDocumentCreated } = require("firebase-functions/v2/firestore");
const logger = require("firebase-functions/logger");
const admin = require("firebase-admin");
const nodemailer = require("nodemailer");
const { buildAlertNotification } = require("./src/alertNotifier");

if (!admin.apps.length) {
  admin.initializeApp();
}

const db = admin.firestore();

async function sendOptionalEmail(toEmails, subject, textBody) {
  const smtpHost = process.env.CHIRON_SMTP_HOST;
  const smtpUser = process.env.CHIRON_SMTP_USER;
  const smtpPass = process.env.CHIRON_SMTP_PASS;
  const smtpPort = Number(process.env.CHIRON_SMTP_PORT || 587);
  if (!smtpHost || !smtpUser || !smtpPass || toEmails.length === 0) {
    return false;
  }

  const transporter = nodemailer.createTransport({
    host: smtpHost,
    port: smtpPort,
    secure: smtpPort === 465,
    auth: { user: smtpUser, pass: smtpPass },
  });
  await transporter.sendMail({
    from: process.env.CHIRON_SMTP_FROM || smtpUser,
    to: toEmails.join(", "),
    subject,
    text: textBody,
  });
  return true;
}

exports.onChironUnfitAlertCreated = onDocumentCreated(
  "alerts/{alertId}",
  async (event) => {
    const snapshot = event.data;
    if (!snapshot) {
      return;
    }
    const alertData = snapshot.data();
    if (!alertData || alertData.readiness !== "UNFIT") {
      return;
    }

    const supervisorsSnap = await db
      .collection("surgeons")
      .where("role", "in", ["supervisor", "admin"])
      .get();
    const supervisors = supervisorsSnap.docs.map((doc) => doc.data());

    const notif = buildAlertNotification(alertData, supervisors);
    let fcmDispatched = false;
    let emailDispatched = false;

    if (notif.fcmTokens.length > 0) {
      const fcmResult = await admin.messaging().sendEachForMulticast({
        tokens: notif.fcmTokens,
        notification: { title: notif.title, body: notif.body },
        data: notif.dataPayload,
      });
      fcmDispatched = fcmResult.successCount > 0;
      logger.info("FCM supervisor alert sent", {
        alertId: notif.alertId,
        successCount: fcmResult.successCount,
        failureCount: fcmResult.failureCount,
      });
    }

    try {
      emailDispatched = await sendOptionalEmail(
        notif.supervisorEmails,
        notif.title,
        notif.body
      );
    } catch (err) {
      logger.warn("SMTP alert email failed", { alertId: notif.alertId, error: String(err) });
    }

    await snapshot.ref.update({
      fcm_dispatched: fcmDispatched,
      email_dispatched: emailDispatched,
      notified_at_utc: new Date().toISOString(),
    });
  }
);
