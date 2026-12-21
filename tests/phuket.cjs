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
assert.equal(automaticLines(plan,{arrival:'2027-01-01',text:''}).filter(l=>l.rateId==='hkt-npf-165').length,1);
`,{assert});
