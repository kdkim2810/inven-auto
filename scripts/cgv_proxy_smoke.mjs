#!/usr/bin/env node
const base="https://mcp.aka.page/api/cgv/timetable";
const branches=[
 {name:"CGV 일산",code:"0054",role:"내 관람 지점"},
 {name:"CGV 용산아이파크몰",code:"0013",role:"2024 연간 관객 상위 1위"},
 {name:"CGV 영등포",code:"0059",role:"2024 연간 관객 상위 2위"},
 {name:"CGV 왕십리",code:"0074",role:"2024 연간 관객 상위 3위"}
];
const checks=[
 ...branches.map(b=>({name:b.name+" Avengers 2026-12-16",branch:b,date:"20261216",movie:"30001943"})),
 ...branches.map(b=>({name:b.name+" Snowfall 2026-12-03 control",branch:b,date:"20261203",movie:"30001643"}))
];
let failed=0;
for(const c of checks){
 const u=new URL(base);
 for(const [k,v] of Object.entries({playDate:c.date,theaterCode:c.branch.code,limit:"100",timeoutMs:"20000"}))u.searchParams.set(k,v);
 try{
  const r=await fetch(u,{headers:{accept:"application/json"},signal:AbortSignal.timeout(25000)});
  const raw=await r.text();let b;try{b=JSON.parse(raw)}catch{}
  const rows=b?.data?.timetable;
  if(!r.ok||b?.success!==true||!Array.isArray(rows)){
   failed++;console.log(JSON.stringify({name:c.name,httpStatus:r.status,error:b?.error??raw.slice(0,300)}));continue;
  }
  const matches=rows.filter(x=>String(x.movieCode??"")===c.movie);
  console.log(JSON.stringify({name:c.name,branchCode:c.branch.code,httpStatus:r.status,totalRows:rows.length,movieMatches:matches.length,firstMatches:matches.slice(0,2)}));
 }catch(e){failed++;console.log(JSON.stringify({name:c.name,error:String(e)}));}
}
if(failed)process.exit(1);
