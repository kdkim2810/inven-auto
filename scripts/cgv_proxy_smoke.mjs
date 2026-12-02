#!/usr/bin/env node
const base="https://mcp.aka.page/api/cgv";
const checks=[
 ["Movies 12/16","/movies",{playDate:"20261216",theaterCode:"0054"}],
 ["Timetable all 12/16","/timetable",{playDate:"20261216",theaterCode:"0054",limit:"100"}],
 ["Movies 12/03","/movies",{playDate:"20261203",theaterCode:"0054"}],
 ["Timetable all 12/03","/timetable",{playDate:"20261203",theaterCode:"0054",limit:"100"}]
];
for(const [name,path,params] of checks){
 const u=new URL(base+path);for(const [k,v] of Object.entries(params))u.searchParams.set(k,v);
 const r=await fetch(u,{headers:{accept:"application/json"},signal:AbortSignal.timeout(20000)});
 const raw=await r.text();let b;try{b=JSON.parse(raw)}catch{}
 if(!r.ok||!b?.success){console.log(JSON.stringify({name,httpStatus:r.status,error:b?.error??raw.slice(0,500)}));continue}
 const data=b.data??{};
 const rows=data.movies??data.timetable??[];
 const matches=Array.isArray(rows)?rows.filter(x=>String(x.movieCode??"") === (name.includes("12/16")?"30001943":"30001643")):[];
 console.log(JSON.stringify({name,httpStatus:r.status,total:b.meta?.total??rows.length,rows:rows.slice(0,4),targetMatches:matches.length}));
}
