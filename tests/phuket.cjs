const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync('operations/crm.js','utf8').split('document.addEventListener')[0];
vm.runInNewContext(source+`
const row=(slot,name,category,source='CT-YK · 15')=>({id:slot,slot,name,category,source,region:'Phuket & Krabi',supplier:'Test',basis:category==='Activity'?'Person':'Vehicle',currency:'THB',fleet:[{name:'Sedan',capacity:2,rate:'120'},{name:'SUV',capacity:4,rate:'150'},{name:'Van',capacity:8,rate:'150'}]});
db={rates:[row('hkt','Phuket Airport - Patong Hotel','Airport'),row('cross','Patong Hotel to Krabi Hotel','Inter-hotel'),row('kbv','Krabi Airport to Ao Nang Hotel','Airport'),row('phi','Phi Phi speedboat with lunch · park fee excluded','Activity','CT-YK · 165'),row('hkt-npf-165','Phi Phi National park fee','Activity','CT-YK · 165')]};
const plan={region:'Thailand',stops:[{city:'Phuket',nights:3},{city:'Krabi',nights:2}],nights:5,adults:2,children:0,infants:0,services:[{day:1,name:'Airport transfer Phuket Airport to Phuket Hotel (PVT)'},{day:2,name:'Phi Phi Island tour by speedboat with lunch (SIC)'},{day:4,name:'Intercity transfer Phuket to Krabi (PVT)'},{day:6,name:'Ao Nang hotel to Krabi airport departure'}]};
draft={region:'Thailand'};
assert.equal(automaticRate(plan,plan.services[0],'2027-01-01').id,'hkt');
assert.equal(automaticRate(plan,plan.services[1],'2027-01-01').id,'phi');
assert.equal(automaticRate(plan,plan.services[2],'2027-01-01').id,'cross');
assert.equal(automaticRate(plan,plan.services[3],'2027-01-01').id,'kbv');
assert.equal(automaticLines(plan,{arrival:'2027-01-01',text:'SUV'}).filter(l=>l.vehicle==='SUV').length,3);
assert.equal(automaticLines(plan,{arrival:'2027-01-01',text:''}).filter(l=>l.rateId==='hkt-npf-165').length,0);
`,{assert});
vm.runInNewContext(source+`
const row=(slot,name,category='Activity',basis='Person',source='CT-YK · 0')=>({id:slot,slot,name,category,basis,source,region:'Phuket & Krabi',supplier:'Test',currency:'THB',rate:'100',fleet:basis==='Vehicle'?[{name:'Sedan',capacity:2,rate:'120'},{name:'SUV',capacity:4,rate:'150'},{name:'Van',capacity:8,rate:'150'}]:[]});
const list=[
 row('hkt','Phuket Airport - Patong Hotel','Airport','Vehicle'),
 row('hkt-21','Airport city tour','Airport','Vehicle'),
 row('cross','Patong Hotel to Krabi Hotel','Inter-hotel','Vehicle'),
 row('phi','Phi Phi speedboat with lunch · park fee excluded','Activity','Person','CT-YK · 165'),
 row('hkt-npf-165','Phi Phi national park fee','Activity','Person','CT-YK · 165'),
 row('hkt-24','Phi Phi private pier','Transfer','Vehicle'),
 row('hkt-102','Seven island speedboat dinner · park fee excluded','Activity','Person','CT-YK · 102'),
 row('hkt-npf-102','Seven Island national park fee','Activity','Person','CT-YK · 102'),
 row('hkt-75','Krabi pier private return','Transfer','Vehicle'),
 row('hkt-43','Phuket City Tour or disposal','Disposal','Vehicle'),
 row('hkt-41','City tour and Tiger Kingdom vehicle','Disposal','Vehicle'),row('hkt-282','Tiger Park transfer','Transfer','Vehicle'),
 row('hkt-273','Medium Tiger ticket'),row('hkt-302','Rock Swing ticket'),row('hkt-312','Dolphin regular seat'),
 row('hkt-246','Carnival Magic show & dinner'),row('hkt-381','Carnival Magic transfer','Transfer','Vehicle'),
 row('hkt-380','Hot Spring & Emerald Pool private vehicle','Transfer','Vehicle'),row('hkt-110','Krabi meal','Meal'),
 row('hkt-107','Krabi hot spring · park fee excluded','Activity','Person','CT-YK · 107'),
 row('hkt-npf-107','Krabi park fee','Activity','Person','CT-YK · 107')
];
db={rates:list};
const plan={region:'Thailand',stops:[{city:'Phuket',nights:3},{city:'Krabi',nights:3}],nights:6,adults:4,children:0,infants:0,services:[]};
draft={region:'Thailand'};
function cost(services){return automaticLines({...plan,services},{arrival:'2027-01-01',text:services.map(x=>x.name).join('\\n')});}
let lines=cost([{day:2,name:'Phi Phi Island by Speed Boat with Lunch SIC & transfer PVT (NPF Included)'},{day:5,name:'07 Island Sunset Tour with BBQ Dinner by Speed Boat by SIC & Transfer PVT (NPF not Included)'}]);
assert.equal(lines.filter(x=>x.rateId==='phi').length,1);
assert.equal(lines.filter(x=>x.rateId==='hkt-24').length,1);
assert.equal(lines.filter(x=>x.rateId==='hkt-npf-165').length,1);
assert.equal(lines.filter(x=>x.rateId==='hkt-npf-102').length,0);
assert.equal(lines.filter(x=>x.rateId==='hkt-75').length,1);
lines=cost([{day:3,name:'Phuket City Tour + Tiger Park (Medium Tiger) + Rock Beach Swing + Dolphin Show by PVT basis'}]);
assert.equal(lines.filter(x=>x.basis==='Vehicle').length,1);
assert.equal(lines.filter(x=>x.rateId==='hkt-273').length,1);
assert.equal(lines.filter(x=>x.rateId==='hkt-302').length,1);
assert.equal(lines.filter(x=>x.rateId==='hkt-312').length,1);
lines=cost([{day:2,name:'Phuket City Tour + Tiger Kingdom (Medium Tiger)'}]);
assert.deepEqual(lines.map(x=>x.rateId),['hkt-41','hkt-273']);
lines=cost([{day:1,name:'Arrival Phuket Airport to Patong hotel enroute Tiger Park medium tiger PVT'}]);
assert.deepEqual(lines.map(x=>x.rateId),['hkt','hkt-282','hkt-273']);
lines=cost([{day:1,name:'Arrival Phuket Airport to Patong hotel enroute city tour PVT'}]);
assert.deepEqual(lines.map(x=>x.rateId),['hkt-21']);
lines=cost([{day:4,name:'Patong hotel to Ao Nang hotel PVT'}]);
assert.deepEqual(lines.map(x=>x.rateId),['cross']);
lines=cost([{day:4,name:'Transfer Phuket to Krabi hotel enroute Hot Spring + Emerald Pool PVT (NPF included)'}]);
assert.deepEqual(lines.map(x=>x.rateId),['cross','hkt-380','hkt-110','hkt-npf-107']);
lines=cost([{day:2,name:'Carnival Magic Show with Dinner by PVT basis'}]);
assert.deepEqual(lines.map(x=>x.rateId),['hkt-246','hkt-381']);
lines=cost([{day:1,name:'Arrival Phuket Airport & transfer to hotel + Samet Nangshe + James Bond Island by PVT'}]);
assert.equal(lines.length,2);
assert.equal(lines.filter(x=>!x.rateId).length,1);
lines=cost([{day:5,name:'Hot Spring & Emerald Pool + Tiger Cave with Lunch by SIC basis (NPF Included)'}]);
assert.equal(lines.filter(x=>x.rateId==='hkt-npf-107').length,1);
lines=cost([{day:5,name:'Hot Spring & Emerald Pool with lunch PVT (NPF Included)'}]);
assert.deepEqual(lines.map(x=>x.rateId),['hkt-380','hkt-110','hkt-npf-107']);
lines=cost([{day:5,name:'Hot Spring & Emerald Pool PVT'}]);
assert.deepEqual(lines.map(x=>x.rateId),['hkt-380','hkt-110']);
lines=cost([{day:5,name:'7 Island tour with lunch speedboat SIC'}]);
assert.equal(lines.filter(x=>x.rateId==='hkt-102').length,1);
assert.equal(lines.filter(x=>x.rateId==='hkt-npf-102').length,0);
lines=cost([{day:5,name:'04 Island Tour with Lunch PVT Long Tail Luxury Boat (NPF Included)'}]);
assert.equal(lines.filter(x=>!x.rateId).length,1);
`,{assert});
