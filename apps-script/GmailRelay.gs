/**
 * Idempotent Gmail relay for inven-auto.
 *
 * Deployment:
 * 1. Paste this file into the existing Apps Script project (preserve its /exec URL).
 * 2. Set Script Property GMAIL_RELAY_TOKEN to the same value as GitHub Secret.
 * 3. Deploy > Manage deployments > Edit the existing Web App deployment > New version.
 *
 * Safety policy: PROCESSING/UNKNOWN records are never resent automatically.
 * If execution stops after Gmail accepts the message but before SENT is stored,
 * the record remains PROCESSING and must be reconciled against Gmail Sent manually.
 */
function doPost(e) {
  var payload;
  try {
    payload = JSON.parse((e && e.postData && e.postData.contents) || '{}');
  } catch (err) {
    return json_({ ok: false, error: 'invalid_json' });
  }

  var props = PropertiesService.getScriptProperties();
  var expectedToken = props.getProperty('GMAIL_RELAY_TOKEN') || props.getProperty('RELAY_TOKEN') || '';
  if (!expectedToken || !payload.token || !constantTimeEquals_(String(payload.token), expectedToken)) {
    return json_({ ok: false, error: 'unauthorized' });
  }

  var reportId = String(payload.idempotency_key || payload.report_id || '').trim();
  if (!reportId || reportId.length > 200) {
    return json_({ ok: false, error: 'missing_or_invalid_idempotency_key' });
  }

  var recipient = String(payload.to || payload.recipient || payload.email || '').trim();
  var subject = String(payload.subject || '').trim();
  var textBody = String(payload.text || payload.textBody || payload.body || payload.message || '');
  var htmlBody = String(payload.html || '');
  if (!recipient || !subject || (!textBody && !htmlBody)) {
    return json_({ ok: false, error: 'missing_required_mail_fields' });
  }

  var propertyKey = 'MAIL_' + sha256_(reportId);
  var lock = LockService.getScriptLock();
  try {
    lock.waitLock(20000);
  } catch (err) {
    return json_({ ok: false, delivery_unknown: true, error: 'relay_busy' });
  }

  var existing;
  try {
    cleanupOldLedger_(props);
    existing = props.getProperty(propertyKey);
    if (existing) {
      var record = JSON.parse(existing);
      if (record.status === 'SENT') {
        return json_({ ok: true, duplicate: true, idempotency_key: reportId });
      }
      // PROCESSING/UNKNOWN is deliberately fail-closed. Do not send twice when
      // the previous invocation may have reached Gmail but lost its response.
      return json_({
        ok: false,
        delivery_unknown: true,
        error: 'previous_attempt_' + String(record.status || 'unknown').toLowerCase(),
        idempotency_key: reportId
      });
    }
    props.setProperty(propertyKey, JSON.stringify({
      status: 'PROCESSING',
      created_at: new Date().toISOString()
    }));
  } finally {
    lock.releaseLock();
  }

  try {
    var options = {};
    if (htmlBody) options.htmlBody = htmlBody;
    var imageBase64 = String(payload.image_base64 || '');
    if (imageBase64) {
      var bytes = Utilities.base64Decode(imageBase64);
      var imageBlob = Utilities.newBlob(bytes, 'image/png', 'daily-report.png');
      options.inlineImages = { 'daily-report': imageBlob };
    }
    GmailApp.sendEmail(recipient, subject, textBody || 'HTML 보고서를 확인해 주세요.', options);

    lock.waitLock(20000);
    try {
      props.setProperty(propertyKey, JSON.stringify({
        status: 'SENT',
        created_at: new Date().toISOString()
      }));
    } finally {
      lock.releaseLock();
    }
    return json_({ ok: true, duplicate: false, idempotency_key: reportId });
  } catch (err) {
    // Even a thrown send call can be ambiguous. Persist UNKNOWN and require
    // operator reconciliation rather than risk an automatic duplicate.
    try {
      lock.waitLock(20000);
      try {
        props.setProperty(propertyKey, JSON.stringify({
          status: 'UNKNOWN',
          created_at: new Date().toISOString(),
          error: String(err && err.message || err).slice(0, 300)
        }));
      } finally {
        lock.releaseLock();
      }
    } catch (ignored) {
      // PROCESSING remains fail-closed if even the status write cannot complete.
    }
    var detail = String(err && err.message || err || 'unknown').slice(0, 300);
    console.error('Gmail relay send failed: ' + detail);
    return json_({ ok: false, delivery_unknown: true, error: 'mail_send_result_unknown', detail: detail });
  }
}

function json_(value) {
  return ContentService.createTextOutput(JSON.stringify(value))
    .setMimeType(ContentService.MimeType.JSON);
}

function sha256_(value) {
  var bytes = Utilities.computeDigest(
    Utilities.DigestAlgorithm.SHA_256,
    value,
    Utilities.Charset.UTF_8
  );
  return bytes.map(function (b) {
    var v = (b + 256) % 256;
    return ('0' + v.toString(16)).slice(-2);
  }).join('');
}

function constantTimeEquals_(a, b) {
  if (a.length !== b.length) return false;
  var diff = 0;
  for (var i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

function cleanupOldLedger_(props) {
  var all = props.getProperties();
  var cutoff = Date.now() - 90 * 24 * 60 * 60 * 1000;
  Object.keys(all).forEach(function (key) {
    if (key.indexOf('MAIL_') !== 0) return;
    try {
      var record = JSON.parse(all[key]);
      if (record.created_at && Date.parse(record.created_at) < cutoff) {
        props.deleteProperty(key);
      }
    } catch (ignored) {
      // Preserve malformed records; never silently make an old key sendable.
    }
  });
}
