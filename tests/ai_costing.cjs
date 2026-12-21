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
