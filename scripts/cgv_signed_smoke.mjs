#!/usr/bin/env node
import { spawnSync } from "node:child_process";
const checks = [
  ["Avengers nationwide regions", "https://api.cgv.co.kr/cnm/atkt/searchRegnList?coCd=A420&movNo=30001943&srchKwrd="],
  ["Avengers Ilsan 2026-12-16", "https://cgv.co.kr/api/v1/booking/searchMovScnInfo?coCd=A420&siteNo=0054&scnYmd=20261216&rtctlScopCd=08"],
  ["Snowfall Ilsan 2026-12-03 control", "https://cgv.co.kr/api/v1/booking/searchMovScnInfo?coCd=A420&siteNo=0054&scnYmd=20261203&rtctlScopCd=08"]
];
for (const [name,url] of checks) {
  const result = spawnSync(process.execPath, ["scripts/cgv_fetch.mjs", url], {encoding:"utf8",timeout:60000});
  if (result.status !== 0) {
    console.error(JSON.stringify({name,error:result.stderr.slice(0,1000)}));
    process.exit(1);
  }
  let body;
  try { body = JSON.parse(result.stdout); } catch {
    console.error(JSON.stringify({name,error:"invalid transport JSON",stdout:result.stdout.slice(0,1000)}));
    process.exit(1);
  }
  if (body.httpStatus !== 200 || body.body?.statusCode !== 0 || !Array.isArray(body.body?.data)) {
    console.error(JSON.stringify({name,httpStatus:body.httpStatus,preview:body.preview,body:body.body}));
    process.exit(1);
  }
  const target = name.includes("Avengers Ilsan") ? "30001943" : name.includes("Snowfall") ? "30001643" : null;
  const matches = target ? body.body.data.filter(x => String(x.movNo ?? "") === target).length : null;
  console.log(JSON.stringify({name,httpStatus:body.httpStatus,count:body.body.data.length,targetMovieMatches:matches}));
}
