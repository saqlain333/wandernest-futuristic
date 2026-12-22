const assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('operations/crm.js','utf8').split('document.addEventListener')[0];
vm.runInNewContext(source+`
const counts={adults:2,children:0,infants:0};
const rate=(slot,category,basis,extra={})=>({id:slot,slot,category,basis,region:'Bali',city:'Bali',
  name:'Tariff '+slot,supplier:'Synthetic',currency:'IDR',rate:'100',child:'',infant:'',fleet:[],
  approved:true,start:'2027-01-01',end:'2027-12-31',...extra});
db={rates:[
  rate('kuta','Airport','Vehicle'),rate('ubud','Airport','Vehicle'),rate('full','Disposal','Vehicle'),
  ...['water','temple','dance','lake','gate','tanah','view','rice','swing'].map(s=>rate(s,'Activity','Person'))
]};
const plan=f=>baliShort({region:'Bali',text:f,arrival:'2027-03-01'},counts);
for(const text of ['4 Kuta & 2 Ubud','4N Kuta + 2N Ubud','Kuta 4 nights and Ubud 2 nights','4 nights in Kuta, 2 nights in Ubud','4 Kuta aur 2 Ubud 2 adults','4 Kuta 2 Ubud land only']){
  const p=plan(text);
  assert.equal(p.nights,6,text);
  assert.equal(p.stops.map(s=>s.city+' '+s.nights).join(','),'Kuta 4,Ubud 2');
  assert.equal(p.services.find(x=>x.slot==='move').day,5);
  assert.equal(p.services.at(-1).day,7);
  assert.equal(validatePlan(p),6);
  draft={region:'Bali'};
  const lines=automaticLines(p,{arrival:'2027-03-01'});
  assert.equal(lines.filter(l=>!l.rateId).length,1);
  assert.equal(lines.filter(l=>l.category==='Disposal').length,3);
  assert.equal(lines.find(l=>l.category==='Inter-hotel').day,5);
}
assert.equal(plan('4 Kuta 2 Ubud + Nusa Penida'),null);
assert.equal(plan('4 Kuta 2 Ubud with hotels'),null);
assert.equal(plan('2 Ubud 4 Kuta').services.find(x=>x.slot==='move').day,3);
assert.equal(plan('2 Ubud 4 Kuta').services.filter(x=>x.slot==='view').length,1);
assert.equal(plan('2 Ubud').stops[0].city,'Ubud');
assert.equal(baliShort({region:'Bali',text:'4 Kuta 2 Ubud',scope:'Include hotels'},counts),null);
const p=plan('4 Kuta 2 Ubud');
draft=undefined;
assert.equal(missingAutomaticRates(p,{arrival:'2027-03-01'}).length,0);
assert.equal(missingAutomaticRates({...p,services:[...p.services,{day:2,name:'unknown activity'}]},{arrival:'2027-03-01'}).length,1);
assert.equal(automaticRate(p,{day:1,name:'Suggested: Airport pickup DPS to Kuta hotel PVT'},'2027-03-01').id,'kuta');
assert.equal(automaticRate(p,{day:5,name:'Private full-day vehicle disposal · Kintamani'},'2027-03-01').id,'full');
assert.equal(automaticRate(p,{day:5,name:'Tegallalang rice terraces admission'},'2027-03-01').id,'rice');
assert.equal(automaticRate(p,{day:5,name:'Aloha swing'},'2027-03-01'),null);
assert.equal(automaticRate(p,{day:2,name:'Uluwatu temple and Kecak dance'},'2027-03-01'),null);
assert.equal(automaticRate(p,{day:1,name:'Airport pickup DPS to Kuta hotel'},'2028-01-01').id,'kuta');
assert.equal(automaticRate(p,{day:1,name:'Airport pickup and drop DPS to Kuta hotel'},'2027-03-01'),null);
assert.equal(automaticRate(p,{day:1,name:'Airport pickup DPS to Kuta hotel SIC'},'2027-03-01'),null);
db.rates.push(rate('kuta','Airport','Vehicle',{id:'another'}));
assert.equal(automaticRate(p,{day:1,name:'Airport pickup DPS to Kuta hotel'},'2027-03-01'),null);

db.rates=[rate('south','Airport','Vehicle',{name:'DPS airport ↔ Hotel (Nusa Dua / Sanur)',slot:''})];
assert.equal(automaticRate({region:'Bali',stops:[{city:'Nusa Dua',nights:3}]},{day:1,name:'DPS airport pickup Nusa Dua hotel'},'2027-03-01').id,'south');
const airport=rate('pickup','Airport','Vehicle',{name:'BKK Airport TO PATTAYA HOTEL',region:'Bangkok & Pattaya',city:'Pattaya'});
db.rates=[airport,{...airport,id:'drop',name:'PATTAYA HOTEL TO BKK Airport'}];
assert.equal(automaticRate({region:'Thailand',stops:[{city:'Pattaya',nights:3}]},{day:4,name:'PATTAYA HOTEL TO BKK Airport'},'2027-03-01').id,'pickup');
// Regression: actual AI wording from 2N Pattaya + 2N Bangkok.
const th=(id,city,category,basis,name)=>rate(id,category,basis,{region:'Bangkok & Pattaya',city,name,currency:'THB'});
db.rates=[
  th('bkk','Pattaya','Airport','Vehicle','BKK Airport TO PATTAYA HOTEL'),
  th('dmk','Pattaya','Airport','Vehicle','DMK AIRPORT TO PATTAYA HOTEL'),
  th('move','Pattaya','Inter-hotel','Vehicle','PATTAYA HOTEL TO BANGKOK HOTEL'),
  th('alc','Pattaya','Activity','Person','ALCAZAR NORMAL PATTAYA'),
  th('alc-ride','Pattaya','Transfer','Unit','ALCAZAR NORMAL PATTAYA · private pickup and drop'),
  th('vip','Pattaya','Activity','Person','ALCAZAR VIP PATTAYA'),
  th('vip-ride','Pattaya','Transfer','Unit','ALCAZAR VIP PATTAYA · private pickup and drop'),
  th('garden','Pattaya','Activity','Person','NONG NOOCH GARDEN with Show WITH INDIAN LUNCH PATTAYA'),
  th('garden-ride','Pattaya','Transfer','Unit','NONG NOOCH GARDEN with Show WITH INDIAN LUNCH PATTAYA · private pickup and drop'),
  th('tram','Pattaya','Activity','Person','NONG NOOCH GARDEN with Show WITH INDIAN LUNCH + TRAM RIDE'),
  th('tram-ride','Pattaya','Transfer','Unit','NONG NOOCH GARDEN with Show WITH INDIAN LUNCH + TRAM RIDE · private pickup and drop'),
  th('safari','Bangkok','Activity','Person','SAFARI WORLD WITH MARINE PARK AND LUNCH BANGKOK'),
  th('safari-ride','Bangkok','Transfer','Vehicle','BANGKOK TO SAFARI TO BANGKOK HOTEL'),
  th('bkk-bangkok','Bangkok','Airport','Vehicle','BKK Airport TO BANGKOK HOTEL'),
  th('dmk-drop','Bangkok','Airport','Vehicle','Bangkok Hotel TO DMK AIRPORT'),
];
const thai={region:'Thailand',stops:[{city:'Pattaya',nights:2},{city:'Bangkok',nights:2}],...counts,services:[
  {day:1,name:'Airport transfer – Bangkok Airport to Pattaya (PVT)'},
  {day:1,name:'Alcazar Show (PVT)'},
  {day:2,name:'Nong Nooch Safari (PVT)'},
  {day:3,name:'Intercity transfer – Pattaya to Bangkok (PVT)'},
  {day:4,name:'Safari World (PVT)'},
  {day:5,name:'Bangkok hotel to Bangkok airport (PVT)'}
]};
const thaiValues={arrival:'2027-03-01',text:'2N Pattaya 2N Bangkok Alcazar and Nong Nooch'};
draft={region:'Thailand'};
const thaiLines=automaticLines(thai,thaiValues);
assert.equal(thaiLines.map(l=>l.rateId).join(','),'bkk,alc,alc-ride,garden,garden-ride,move,safari,safari-ride,bkk-bangkok');
assert.match(thaiLines[0].label,/BKK assumed/);
assert.match(thaiLines[3].label,/no safari ride priced/);
assert.equal(missingAutomaticRates(thai,thaiValues).length,0);
const thaiCase=(services,values={})=>automaticLines({...thai,services}, {...thaiValues,...values});
assert.equal(thaiCase([{day:1,name:'DMK airport to Pattaya (PVT)'}]).map(l=>l.rateId).join(','),'dmk');
assert.equal(thaiCase([{day:5,name:'Bangkok hotel to DMK airport departure'}]).map(l=>l.rateId).join(','),'dmk-drop');
assert.equal(thaiCase([{day:1,name:'Alcazar VIP (PVT)'},{day:1,name:'Alcazar VIP return transfer'}]).map(l=>l.rateId).join(','),'vip,vip-ride');
assert.equal(thaiCase([{day:2,name:'Nong Nooch with tram ride (PVT)'}]).map(l=>l.rateId).join(','),'tram,tram-ride');
assert.equal(thaiCase([{day:1,name:'Alcazar show tickets (PVT)'}]).map(l=>l.rateId).join(','),'alc');
assert.equal(thaiCase([{day:1,name:'Alcazar show (PVT)'}],{tourMode:'Not required'}).map(l=>l.rateId).join(','),'alc');
assert.equal(thaiCase([{day:2,name:'Nong Nooch Safari (PVT)'}],{text:'Nong Nooch Safari'}).filter(l=>l.rateId).length,0);
assert.equal(thaiCase([{day:1,name:'Bangkok Airport to Pattaya via tiger zoo (PVT)'}]).filter(l=>l.rateId).length,0);
assert.equal(thaiCase([{day:1,name:'Bangkok airport to Pattaya SIC'}]).filter(l=>l.rateId).length,0);
const vn=(id,city,category,basis,name,slot,source)=>rate(id,category,basis,{region:'Vietnam',city,name,slot,source,currency:'USD'});
db.rates=[vn('dan','Da Nang','Airport','Vehicle','Da Nang airport ↔ city hotel','tsa-airport','3.ROAD · 1'),
          vn('han','Hanoi','Airport','Vehicle','Hanoi airport ↔ city hotel','tsa-airport','3.ROAD · 2'),
          vn('fee','Hanoi','Other','Person','Operations fee and daily water','tsa-operations','3.ROAD · 3')];
const v={region:'Vietnam',stops:[{city:'Da Nang',nights:3},{city:'Hanoi',nights:2}],services:[{day:1,name:'Da Nang airport pickup PVT'},{day:4,name:'Da Nang airport drop'},{day:4,name:'Hanoi airport pickup'},{day:6,name:'Hanoi hotel to airport departure'}]};
draft={region:'Vietnam'};
const vl=automaticLines(v,{arrival:'2027-03-01'});
assert.equal(vl.map(l=>l.rateId).join(','),'dan,dan,han,han,fee');
assert.equal(vl.at(-1).qty,6);
assert.equal(automaticRate(v,{day:1,name:'Da Nang airport pickup SIC'},'2027-03-01'),null);
console.log('AI costing routes, matches, exceptions and day allocation passed');
`,{assert,console,Date,Map,Set});
vm.runInNewContext(source+`
const fee=(id,city,category='Activity',basis='Person',name=id,extra={})=>({id,slot:id,category,basis,name,region:'Phuket & Krabi',city,source:'CT-YK · fixture',currency:'THB',rate:'100',child:'80',infant:'0',fleet:[],...extra});
db={rates:[
 fee('hkt','Phuket','Airport','Vehicle'),fee('kbv','Krabi','Airport','Vehicle'),fee('cross','Phuket','Inter-hotel','Vehicle'),
 fee('phi','Phuket'),fee('hkt-100','Krabi'),fee('four','Krabi'),fee('hkt-41','Phuket','Disposal','Vehicle'),fee('hkt-273','Phuket'),
 fee('hkt-380','Krabi','Transfer','Vehicle'),fee('hkt-110','Krabi','Meal')
]};
const counts={adults:4,children:0,infants:0};
const f={region:'Thailand',arrival:'2027-01-10',text:'2 Krabi 3 Phuket',scope:'Land only · no hotel'};
for(const text of ['2 Krabi 3 Phuket','2N Krabi + 3N Phuket','Krabi 2 nights Phuket 3 nights','2 nights in Krabi aur 3 nights in Phuket 4 pax']){
 const p=landShort({...f,text},counts);
 assert.equal(p.stops.map(s=>s.city+' '+s.nights).join(','),'Krabi 2,Phuket 3',text);
 assert.equal(validatePlan(p),5);assert.equal(missingAutomaticRates(p,f).length,0);
 draft={region:'Thailand'};
 const lines=automaticLines(p,f);
 assert.equal(lines.map(l=>l.rateId).join(','),'kbv,hkt-100,cross,phi,hkt-41,hkt-273,hkt',text);
 assert.equal(lines.find(l=>l.rateId==='cross').day,3);
 assert.equal(lines.at(-1).day,6);
 assert.equal(preferShortPlan({...p,services:[p.services[0],p.services.at(-1)]},p,f),true);
 assert.equal(preferShortPlan({...p,services:[...p.services,{day:2,name:'unknown optional attraction'}]},p,f),true);
 assert.equal(preferShortPlan({...p,stops:[...p.stops].reverse()},p,f),true);
 assert.equal(preferShortPlan(p,p,f),false);
}
const reverse=landShort({...f,text:'3 Phuket 2 Krabi'},counts);
assert.equal(missingAutomaticRates(reverse,f).length,0);
assert.equal(reverse.services.find(x=>/inter-hotel/.test(x.name)).day,4);
assert.equal(landShort({...f,text:'2 Krabi 3 Phuket with private boat'},counts),null);
assert.equal(landShort({...f,text:'2 Krabi 3 Phuket',scope:'Include hotels'},counts),null);
assert.equal(landShort({...f,text:'2 Krabi 3 Phuket',tourMode:'Private (PVT)'},counts),null);
assert.equal(landShort({...f,text:'4 Phuket'},counts).stops[0].nights,4);
const vn=(id,city,category,basis,name,slot,source)=>fee(id,city,category,basis,name,{region:'Vietnam',slot,source,currency:'USD'});
db.rates=[
 vn('dan','Da Nang','Airport','Vehicle','Da Nang airport ↔ city hotel','tsa-airport','3.ROAD · 1'),
 vn('han','Hanoi','Airport','Vehicle','Hanoi airport ↔ city hotel','tsa-airport','3.ROAD · 2'),
 vn('bana','Da Nang','Activity','Person','SIC · Full day Bana Hills with buffet lunch (L)','','6.SIC TOURS · 1'),
 vn('hoian','Da Nang','Activity','Person','SIC · Marble Mountains and Hoi An','','6.SIC TOURS · 2'),
 vn('halong','Hanoi','Activity','Person','SIC · Ha Long Bay day cruise with lunch','','6.SIC TOURS · 3')
];
const vf={...f,region:'Vietnam',text:'3 Da Nang 2 Hanoi'};
const v=landShort(vf,counts);
assert.equal(v.services.filter(x=>x.day===4).length,2);
assert.equal(missingAutomaticRates(v,vf).length,0);
assert.equal(v.services.filter(x=>/SIC/.test(x.name)).length,3);
console.log('Short route itinerary, automatic pricing, direction, and fallback checks passed');
`,{assert,console,Date,Map,Set});
vm.runInNewContext(source+`
const rate={id:'a',category:'Hotel',name:'Demo · Deluxe BB',supplier:'Synthetic',city:'Phuket',currency:'THB',source:'Hotel contract · Demo',start:'2027-01-01',end:'2027-01-10',rate:'100'};
const second={...rate,id:'b',start:'2027-01-11',end:'2027-03-31',rate:'120'};
const item={day:1,nights:4,qty:2,rateId:'a'};
const split=splitHotelStay(item,rate,'2027-01-09',[rate,second],'2026-12-22');
assert.equal(JSON.stringify(split.map(x=>[x.day,x.nights,x.qty,x.rateId])),JSON.stringify([[1,2,2,'a'],[3,2,2,'b']]));
assert.throws(()=>splitHotelStay(item,rate,'2027-01-09',[rate],'2026-12-22'),/No unique hotel contract rate/);
assert.throws(()=>splitHotelStay(item,rate,'2027-01-09',[rate,{...second,start:'2027-01-10'}],'2026-12-22'),/No unique hotel contract rate/);
console.log('Hotel season splitting, gap and overlap checks passed');
`,{assert,console,Date,Map,Set});
