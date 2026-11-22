/** Gmail relay for GitHub Actions. Deploy as a web app executing as the owner. */
function doPost(e) {
  const props = PropertiesService.getScriptProperties();
  const expected = props.getProperty('RELAY_TOKEN') || '';
  let data;
  try {
    data = JSON.parse((e && e.postData && e.postData.contents) || '{}');
    if (!expected || !constantTimeEquals(String(data.token || ''), expected)) {
      return json({ ok: false, error: 'unauthorized' });
    }
    const to = String(data.to || '').trim();
    const subject = String(data.subject || '').trim();
    const textBody = String(data.text || '');
    const htmlBody = String(data.html || '');
    if (!to || !subject || !textBody || !htmlBody) throw new Error('Missing required mail fields');
    const options = { htmlBody: htmlBody, name: '자동화 일일 보고' };
    if (data.image_base64) {
      const bytes = Utilities.base64Decode(String(data.image_base64));
      if (bytes.length > 2 * 1024 * 1024) throw new Error('Inline image exceeds 2 MB');
      options.inlineImages = {
        'daily-report': Utilities.newBlob(bytes, 'image/png', 'daily-report.png')
      };
    }
    GmailApp.sendEmail(to, subject, textBody, options);
    return json({ ok: true });
  } catch (err) {
    return json({ ok: false, error: String(err && err.message || err) });
  }
}
function constantTimeEquals(a, b) {
  if (a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}
function json(value) {
  return ContentService.createTextOutput(JSON.stringify(value))
    .setMimeType(ContentService.MimeType.JSON);
}