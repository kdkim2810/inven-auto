#!/usr/bin/env node
// CGV read-only API transport. Native Node/Undici fetch has a TLS fingerprint
// accepted by CGV where curl/curl_cffi may receive Cloudflare HTTP 403.
const url = process.argv[2];
if (!url) { console.error("Usage: node scripts/cgv_fetch.mjs <url>"); process.exit(2); }
const origin = "https://cgv.co.kr/";
const referer = "https://cgv.co.kr/cnm/movieBook/movie";
const ua = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/151.0.0.0 Safari/537.36";
const cookies = new Map();
function absorb(headers) {
  for (const value of headers.getSetCookie?.() ?? []) {
    const pair = value.split(";", 1)[0];
    const i = pair.indexOf("=");
    if (i > 0) cookies.set(pair.slice(0, i), pair.slice(i + 1));
  }
}
async function bootstrap() {
  try {
    const r = await fetch(origin, {
      headers: {
        accept: "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "accept-language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
        "sec-fetch-dest": "document", "sec-fetch-mode": "navigate",
        "sec-fetch-site": "none", "upgrade-insecure-requests": "1", "user-agent": ua
      }, signal: AbortSignal.timeout(15000)
    });
    absorb(r.headers); await r.arrayBuffer();
  } catch { /* bootstrap cookie is optional; API response is authoritative */ }
}
async function main() {
  await bootstrap();
  let response;
  for (let attempt = 0; attempt < 3; attempt++) {
    const headers = {
      accept: "application/json", "accept-language": "ko-KR",
      "cache-control": "no-cache", pragma: "no-cache", referer,
      "sec-fetch-dest": "empty", "sec-fetch-mode": "cors",
      "sec-fetch-site": "same-origin", "user-agent": ua
    };
    if (cookies.size) headers.cookie = [...cookies].map(([k,v]) => k + "=" + v).join("; ");
    response = await fetch(url, {headers, redirect:"follow", signal:AbortSignal.timeout(20000)});
    absorb(response.headers);
    if (response.status !== 403 || attempt === 2) break;
    cookies.clear();
    await new Promise(resolve => setTimeout(resolve, 400 * (attempt + 1)));
    await bootstrap();
  }
  const raw = await response.text();
  let body = null; try { body = JSON.parse(raw); } catch {}
  process.stdout.write(JSON.stringify({httpStatus:response.status, body, preview:raw.slice(0,300), transport:"node-undici"}));
}
main().catch(e => { console.error(e.name + ": " + e.message); process.exit(1); });
