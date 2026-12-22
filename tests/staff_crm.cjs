const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('operations/crm.js','utf8').split('document.addEventListener')[0];
const fields={query:{value:''},regionFilter:{value:'All destinations'},kind:{value:'All services'},approval:{value:'All states'},matches:{},rateList:{querySelectorAll:()=>[]},markAll:{},rateBtn:{},main:{}};
vm.runInNewContext(source+`
const fixture={id:'a'.repeat(24),name:'Synthetic ticket',region:'Bali',city:'Kuta',category:'Activity',supplier:'Test',source:'Test',basis:'Person',currency:'IDR',rate:'100',child:'',fleet:[],approved:true,start:'',end:''};
db={accessRole:'staff',rates:[fixture],regions:['Bali'],today:'2026-12-22'};
assert(!rateGrid(false).includes('markAll'));
assert(!rateGrid(false).includes('rateBtn'));
rateRows(false);
assert(fields.rateList.innerHTML.includes('Synthetic ticket'));
assert(!fields.rateList.innerHTML.includes('rateEdit'));
assert(!fields.rateList.innerHTML.includes('data-rate='));
db.accessRole='admin';
assert(rateGrid(false).includes('markAll'));
rateRows(false);
assert(fields.rateList.innerHTML.includes('rateEdit'));
assert(fields.rateList.innerHTML.includes('data-rate='));
`,{assert,fields,document:{getElementById:id=>fields[id]}});
console.log('Staff supplier catalogue is read-only; admin controls preserved.');
