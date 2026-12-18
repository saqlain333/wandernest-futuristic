const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('operations/voucher-studio.html','utf8').split('<script>')[1].split('</script>')[0];
new vm.Script(source);
const sourceBlock=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b,source.indexOf(a)));
const fields=new Map(Object.entries({arrival:'2026-12-19',departure:'2026-12-26',destination:'Thailand',guest:'Sample Guest',pax:'2 Adults',flight0:'AI - 2376',flight1:'HKT',flight2:'19:45',flight3:'AI - 2377',flight4:'HKT',flight5:'22:30',notes:'INTERNAL'}));
const hotels=[['Hotel A','2026-12-19','2026-12-20','','','Phuket'],['Hotel B (Booked By Agent)','2026-12-20','2026-12-23','','','Krabi'],['Hotel A','2026-12-23','2026-12-26','','','Phuket']];
const days=['Arrival at Phuket Airport to Phuket hotel by PVT','11:00 Transfer Phuket to Krabi','13:30 Sunset Tour SIC with PVT transfers (NPF Included)','10:00 Hot Spring','11:00 Transfer Krabi to Phuket','07:30 Island Tour','11:00 City Tour','18:30 Phuket airport drop'].map(x=>[x]);
const ctx={fields,hotels,days,sectors:{Arrival:{airport:'DEL',time:'13:40'}},$:()=>({})};
vm.runInNewContext(sourceBlock('function serviceRow','// Ask only')+sourceBlock('function voucherDate','function guestNotes')+sourceBlock('let supplierTrip;','function teamKey')+
'prepareSupplier(fields,hotels,days);this.text=c=>supplierText(supplierTrip,c,"@Team");',ctx);
const msg=ctx.text('');
for(const s of ['*Sample Guest X 02*','DEL (01:40 PM) HKT (07:45 PM)','01 N Phuket','03 N Krabi','03 N Phuket','Booked By Agent','NPF Included','01:30 PM','26 Dec -','06:30 PM','Flight No. AI - 2376'])assert(msg.includes(s),s);
assert(!msg.includes('INTERNAL'));
const a=ctx.text('Phuket'),b=ctx.text('Krabi');
assert(a.includes('Transfer Phuket to Krabi')&&!b.includes('Transfer Phuket to Krabi'));
assert(b.includes('Transfer Krabi to Phuket')&&!a.includes('Transfer Krabi to Phuket'));
assert(!a.includes('Sunset Tour')&&!b.includes('Hotel A'));
