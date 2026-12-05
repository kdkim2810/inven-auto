const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const crypto = require('node:crypto');

function harness(sendError) {
  const store = { GMAIL_RELAY_TOKEN: 'secret-token' };
  const sent = [];
  const properties = {
    getProperty: key => Object.prototype.hasOwnProperty.call(store, key) ? store[key] : null,
    setProperty: (key, value) => { store[key] = value; },
    deleteProperty: key => { delete store[key]; },
    getProperties: () => ({ ...store }),
  };
  const context = {
    PropertiesService: { getScriptProperties: () => properties },
    LockService: { getScriptLock: () => ({ waitLock: () => {}, releaseLock: () => {} }) },
    GmailApp: { sendEmail: (...args) => {
      if (sendError) throw new Error('simulated send ambiguity');
      sent.push(args);
    } },
    Utilities: {
      DigestAlgorithm: { SHA_256: 'SHA-256' },
      Charset: { UTF_8: 'UTF-8' },
      computeDigest: (_algorithm, value) => Array.from(crypto.createHash('sha256').update(value).digest()).map(b => b > 127 ? b - 256 : b),
      base64Decode: value => Buffer.from(value, 'base64'),
      newBlob: (bytes, mimeType, name) => ({ bytes, mimeType, name }),
    },
    ContentService: {
      MimeType: { JSON: 'application/json' },
      createTextOutput: value => ({
        value,
        setMimeType: () => ({ value }),
      }),
    },
    Date,
  };
  vm.runInNewContext(fs.readFileSync('apps-script/GmailRelay.gs', 'utf8'), context);
  return {
    doPost: context.doPost,
    sent,
    props: store,
    call: (overrides = {}) => {
      const payload = {
        token: 'secret-token',
        to: 'owner@example.com',
        subject: 'daily report',
        text: 'report text',
        html: '<b>report</b>',
        idempotency_key: '2026-12-04:initial',
        ...overrides,
      };
      return JSON.parse(context.doPost({ postData: { contents: JSON.stringify(payload) } }).value);
    },
  };
}

test('first request sends once; repeated idempotency key is acknowledged without another send', () => {
  const h = harness(false);
  const first = h.call();
  const second = h.call();
  assert.equal(first.ok, true);
  assert.equal(first.duplicate, false);
  assert.equal(second.ok, true);
  assert.equal(second.duplicate, true);
  assert.equal(h.sent.length, 1);
});

test('PROCESSING state is fail-closed and never sends a second time', () => {
  const h = harness(false);
  const cryptoKey = 'MAIL_' + crypto.createHash('sha256').update('2026-12-04:initial').digest('hex');
  h.props[cryptoKey] = JSON.stringify({ status: 'PROCESSING', created_at: new Date().toISOString() });
  const result = h.call();
  assert.equal(result.ok, false);
  assert.equal(result.delivery_unknown, true);
  assert.equal(h.sent.length, 0);
});

test('send exception is marked UNKNOWN and not automatically retried', () => {
  const h = harness(true);
  const first = h.call();
  const second = h.call();
  assert.equal(first.ok, false);
  assert.equal(first.delivery_unknown, true);
  assert.equal(second.ok, false);
  assert.equal(h.sent.length, 0);
});

test('invalid token and missing idempotency key are rejected', () => {
  const h = harness(false);
  assert.equal(h.call({ token: 'wrong' }).error, 'unauthorized');
  assert.equal(h.call({ idempotency_key: '' }).error, 'missing_or_invalid_idempotency_key');
  assert.equal(h.sent.length, 0);
});
