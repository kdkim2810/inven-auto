#!/usr/bin/env node
const base = "https://mcp.aka.page/api/cgv";
const checks = [
  ["Avengers Ilsan movies 2026-12-16", "/movies", {playDate:"20261216",theaterCode:"0054"}],
  ["Avengers Ilsan timetable 2026-12-16", "/timetable", {playDate:"20261216",theaterCode:"0054",movieCode:"30001943"}],
  ["Snowfall Ilsan movies 2026-12-03", "/movies", {playDate:"20261203",theaterCode:"0054"}],
  ["Snowfall Ilsan timetable 2026-12-03", "/timetable", {playDate:"20261203",theaterCode:"0054",movieCode:"30001643"}]
];
for (const [name,path,params] of checks) {
  const url = new URL(base + path);
  for (const [key,value] of Object.entries(params)) url.searchParams.set(key,value);
  const response = await fetch(url, {headers:{accept:"application/json"},signal:AbortSignal.timeout(20000)});
  const raw = await response.text();
  let body; try { body = JSON.parse(raw); } catch {}
  if (!response.ok || !body || body.success !== true) {
    console.error(JSON.stringify({name,httpStatus:response.status,preview:raw.slice(0,1000)}));
    process.exit(1);
  }
  const data = body.data ?? {};
  const rows = data.timetable ?? data.movies ?? data;
  console.log(JSON.stringify({name,httpStatus:response.status,total:body.meta?.total ?? (Array.isArray(rows)?rows.length:null),dataPreview:Array.isArray(rows)?rows.slice(0,3):data}));
}
