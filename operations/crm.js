'use strict';
const $ = id => document.getElementById(id);
const esc = x => String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icon = key => `<svg class="i" aria-hidden="true"><use href="#i-${key}"/></svg>`;
const uid = () => crypto.randomUUID().replaceAll('-','').slice(0,24);
const btn = (title,act,idx='',cls='',symbol='') => `<button type="button" class="${cls}" data-act="${act}" data-id="${esc(idx)}">${symbol?icon(symbol):''}${esc(title)}</button>`;
const mini = (title,act,idx,symbol) => `<button type="button" class="icon" aria-label="${esc(title)}" title="${esc(title)}" data-act="${act}" data-id="${esc(idx)}">${icon(symbol)}</button>`;
const fmt = (val,cur) => val==null?'—':cur+' '+Number(val).toLocaleString(cur==='INR'?'en-IN':'en-US',{maximumFractionDigits:2});
const dateStr = s => s?new Date(s.slice(0,10)+'T00:00:00Z').toLocaleDateString('en-GB',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}):'Dates open';
const offset = (s,n) => s&&Number.isFinite(Date.parse(s))?new Date(Date.parse(s)+86400000*n).toISOString().slice(0,10):'';
const options = (list,v) => list.map(x=>`<option ${x===v?'selected':''}>${esc(x)}</option>`).join('');
const select = (label,k,v,list,cls='') => `<label class="${cls}">${label}<select name="${k}">${options(list,v)}</select></label>`;
function field(label,k,v='',type='text',cls='',hint='',extra=''){
  const attrs=`name="${k}" placeholder="${esc(hint)}" ${extra}`;
  return `<label class="${cls}">${label}${type==='textarea'?`<textarea ${attrs}>${esc(v)}</textarea>`:
    `<input type="${type}" ${attrs} value="${esc(v)}" ${type==='number'?'min="0" step="any"':''}>`}</label>`;
}
const check = (title,k,checked=false) => `<label class="check"><input type="checkbox" name="${k}" ${checked?'checked':''}>${title}</label>`;
const banner = (text,style='warn') => `<div class="banner ${style}">${icon('circle-alert')}<div>${esc(text)}</div></div>`;
const tag = (s,cls='') => `<span class="pill ${cls}">${esc(s)}</span>`;
const statusTag=s=>tag(s,({Approved:'ok',Sent:'blue',Confirmed:'ok',Costing:'warn'})[s]||'');
const ctrl = (label,id,values) => `<select aria-label="${label}" id="${id}">${options([label,...values])}</select>`;
const search = (id,hint)=>`<div class="search">${icon('search')}<input type="search" id="${id}" placeholder="${hint}" aria-label="${hint}"></div>`;
const heading = (title,sub,buttons='')=>`<div class="heading"><div><h1>${esc(title)}</h1>${sub?`<p>${esc(sub)}</p>`:''}</div><div class="actions">${buttons}</div></div>`;
const pair=(k,v)=>`<div class="pair"><span>${esc(k)}</span><b>${esc(v)}</b></div>`;
const makeTable=(heads,rows,empty='Nothing here yet')=>`<div class="scroll"><table><thead><tr>${heads.map(x=>`<th>${esc(x)}</th>`).join('')}</tr></thead><tbody>${rows||`<tr><td colspan="${heads.length}" class="empty">${icon('inbox')}<strong>${esc(empty)}</strong></td></tr>`}</tbody></table></div>`;
const sections=['Enquiries','Quotations','Bookings','Supplier rates'];
const kinds=['Airport','Inter-hotel','Disposal','Transfer','Activity','Meal','Hotel','Flight','Guide','Other'];
const bases=['Vehicle','Person','Room/night','Unit'];
const types=['inbox','file-text','calendar-check','book-open'];
const routeNames=['Bali','Bangkok & Pattaya','Phuket & Krabi'];
const initialNights=[5,4,5];
let db,view=0,draft,price,locked,dirty=false,seq=0,timer,messageTimer,writer=false,modalAction;
let selected=new Set(),preview=[],editIndex,cartDay;
const isAdmin=()=>db?.accessRole==='admin';
const adminOnly=html=>isAdmin()?html:'';
function notify(msg){
  if($('dialog').open){$('error').textContent=msg;return}
  clearTimeout(messageTimer);$('notice').textContent=msg;$('notice').hidden=false;
  messageTimer=setTimeout(()=>$('notice').hidden=true,5500);
}
function show(title,content,action='',save='',big=false){
  const dialog=$('dialog');
  modalAction=action;
  dialog.className=big?'big':'';
  dialog.innerHTML=`<form id="modalForm"><div class="dialoghead"><h2>${esc(title)}</h2>${mini('Close','close','','x')}</div>
    <div class="dialogbody">${content}</div><div id="error" role="alert"></div>
    ${save?`<div class="foot">${btn('Cancel','close')}<button class="primary" type="submit">${esc(save)}</button></div>`:''}</form>`;
  if(!dialog.open)dialog.showModal();
  dialog.scrollTop=0;
  $('modalForm').onsubmit=ev=>{
    ev.preventDefault();
    if(modalAction&&!writer) Promise.resolve().then(()=>modalAction(Object.fromEntries(new FormData(ev.target)))).catch(e=>notify(e.message));
  };
}
function closeModal(){lastInput=null;$('dialog').close();$('dialog').innerHTML='';modalAction=null}
async function request(payload,file,path="api"){
  const res=await fetch('/studio/crm/'+(!payload?(path==='security'?'security':'data'):file?'api?supplier='+encodeURIComponent(payload.supplier):path),
    !payload?{cache:'no-store'}:{method:'POST',headers:{'Content-Type':file?'application/octet-stream':'application/json','X-WN-CRM':'1'},
    body:file||JSON.stringify({...payload,revision:db.revision})});
  const data=await res.json().catch(()=>null);
  if(!res.ok||!data)throw Error(data?.error||'Private workspace unavailable. Please try again.');
  return data;
}
async function write(payload){
  if(writer)throw Error('A save is already in progress.');
  writer=true;
  const oldFocus=document.activeElement;
  document.body.classList.add('busy');
  $('shell').inert=true;
  $('dialog').inert=true;
  try{
    const change=await request(payload);
    Object.assign(db,change);
    closeModal();
    return change;
  } finally {
    writer=false;$('shell').inert=false;$('dialog').inert=false;
    document.body.classList.remove('busy');oldFocus?.focus({preventScroll:true});
  }
}
function nav(){
  $('here').textContent=draft?'Trip costing':sections[view];
  $('nav').innerHTML=`<span class="navlabel">Workspace</span>`+sections.map((s,i)=>btn(s,'view',i,view===i?'active':'',types[i])).join('')+
    `${btn('Agents','book','','','book-open')}<span class="navlabel">Tools</span>${btn('Company email','emailBlank','','','file-text')}${adminOnly(btn('Staff report','staffReport','','','file-text')+btn('AI memory','learning','','','book-open')+btn(db.alerts?'Security · '+db.alerts+' alerts':'Security','security','','','clock'))}<a href="/studio" target="_blank" rel="noopener">${icon('ticket')}Voucher Studio</a>
    ${adminOnly(`<a href="/studio/crm/classic" target="_blank" rel="noopener">${icon('calculator')}Classic costing</a>`)}`;
  $('today').innerHTML=icon('calendar')+dateStr(db.today);
  $('admin').style.display=isAdmin()?'':'none';
}
async function load(){
  try{db=await request();home(0)}
  catch(e){$('main').innerHTML=banner(e.message)+btn('Retry','retry')+' <a class="btn" href="/studio/login?role=staff&target=crm">Sign in</a>'}
}
const active=x=>['Enquiry','Costing'].includes(x.status);
const quoted=x=>['Sent','Approved'].includes(x.status);
const booked=x=>x.status==='Confirmed';
const due=x=>(active(x)||quoted(x))&&x.job.follow&&x.job.follow<=db.today;
function home(tab,filter=''){
  if(dirty&&!confirm('Leave without saving your changes?'))return;
  draft=null;dirty=false;seq++;clearTimeout(timer);locked=false;view=tab;
  document.body.classList.remove('open');nav();window.scrollTo(0,0);
  if(view===3){ratesPage();return}
  const stats=['Open enquiries','Follow-ups due','Quotations','Confirmed trips'].map((name,i)=>
    `<button class="stat" data-act="stat" data-id="${i}"><span class="tile">${icon(['inbox','clock','file-text','calendar-check'][i])}</span><span><b>${db.jobs.filter([active,due,quoted,booked][i]).length}</b><small>${name}</small></span></button>`).join('');
  const cards=routeNames.map((r,i)=>`<button class="trip ${'abc'[i]}" data-act="start" data-id="${i}"><span><b>${esc(r)}</b><small>${['3N Kuta · 2N Ubud','2N Pattaya · 2N Bangkok','3N Phuket · 2N Krabi'][i]}</small></span><span class="arrow">${icon('arrow-up-right')}</span></button>`).join('');
  const list=`<section class="panel"><div class="toolbar"><h2>${['Enquiry list','Guest quotations','Booking register'][tab]}</h2>
    ${search('find','Search name or ref') }${ctrl('All destinations','dest',db.regions)}
    ${ctrl('All stages','stage',[['Enquiry','Costing','Follow-ups due','Closed','All records'],['Approved','Sent'],['Confirmed','Cancelled']][tab])}</div><div id="list"></div></section>`;
  const starters=`<div class="panel pad"><h3>Start a query</h3><small>Try 3 N Pattaya Coral Alcazar Noong Nooch 3 pax</small><div class="actions blocktop">${btn('Quick estimate','quick','','primary')}${btn('AI Costing','ai')}${btn('Manual Costing','manualStart')}${btn('Paste Itinerary','paste')}</div></div><div class="sectionhead"><h2>Start from an itinerary</h2></div><div class="trips">${cards}</div>`;
  $('main').innerHTML=heading(sections[view],['Manage travel requests and prepare trip costs.','View approved offers and track guest decisions.','Track supplier confirmations and guest payments.'][view],
    btn('Trip workflow','tripQueue')+adminOnly(btn('Reports','reports')+'<a class="btn" href="/studio#register">Agent sales</a>')+btn('Agents','book')+btn('Cost from PDF','pdf')+btn('New enquiry','new','','primary','plus'))+`<div class="stats">${stats}</div>`+
    (tab===0&&!db.jobs.length?starters:'')+list+(tab===0&&db.jobs.length?starters:'');
  if(filter)$('stage').value=filter;
  for(const k of ['find','dest','stage'])$(k).oninput=renderList;
  renderList();
}
function renderList(){
  const q=$('find').value.toLowerCase().trim(),s=$('stage').value,region=$('dest').value;
  const rows=db.jobs.filter(e=>{
    const j=e.job;
    const stageMatch=s==='All stages'?[active,quoted,booked][view](e):s==='All records'||(s==='Follow-ups due'?due(e):s===e.status);
    if(!stageMatch||!(region==='All destinations'||region===j.region||country(j.region)===region))return false;
    if(!q)return true;
    const agent=agentBy(j.agentId);
    return [j.reference,j.contact,j.agent,agent?.person,agent?.phone,agent?.email,j.enquiry,e.bookingRef].join(' ').toLowerCase().includes(q);
  }).sort((a,b)=>b.updated.localeCompare(a.updated)).map(e=>{
    const j=e.job,res=e.result;
    return `<tr data-act="open" data-id="${j.id}"><td><b>${esc(j.agent)}</b><small>${esc(j.reference)} · ${esc(j.channel)}</small></td>
      <td>${esc(routeText(j))}<small>${j.pendingDetails?'Details pending':j.nights+' nights'}</small></td>
      <td><b>${j.pendingDetails&&!j.paxKnown?'—':paxTotal(j)}</b></td>
      <td>${dateStr(j.arrival)}<small class="${due(e)?'late':''}">${view===2?esc(e.supplierStatus)+' supplier':j.follow?'Follow up '+dateStr(j.follow):''}</small></td>
      <td>${statusTag(e.status)}</td><td>${res.ready?fmt(res.selling,j.base):'Pending'}<small>${view===2?'Balance '+fmt(res.selling-e.paid,j.base):''}</small></td>
      <td>${mini('Open record','open',j.id,'chevron-right')}</td></tr>`;
  }).join('');
  $('list').innerHTML=makeTable(['Guest / agent','Trip','Pax','Arrival','Stage','Selling price',''],rows,
    db.jobs.length?'No matching records':view===0?'Choose an itinerary or add your first enquiry':'No records yet');
}


const countries=['Thailand','Bali','Vietnam','Cambodia'];
const country=r=>routeNames.slice(1).includes(r)?'Thailand':r;
const currency=r=>({Thailand:'THB',Bali:'IDR',Vietnam:'USD',Cambodia:'USD'})[country(r)];
const cities={
  Thailand:['Bangkok','Pattaya','Phuket','Krabi','Koh Samui','Chiang Mai','Chiang Rai','Hua Hin','Khao Lak','Koh Phi Phi','Koh Lanta','Koh Tao'],
  Bali:['Kuta','Ubud','Seminyak','Nusa Dua','Sanur','Canggu','Uluwatu','Jimbaran','Nusa Penida','Legian'],
  Vietnam:['Da Nang','Hanoi','Hoi An','Phu Quoc','Ho Chi Minh City','Sapa','Ha Long Bay','Ninh Binh','Hue','Nha Trang','Da Lat','Can Tho'],
  Cambodia:['Siem Reap','Phnom Penh']
};
const routeText=j=>j.stops?.map(s=>s.city+' '+s.nights+'N').join(' → ')||j.region;
function stays(j){
  let day=1;
  return (j.stops||[]).map(s=>{
    const start=day;
    day+=s.nights;
    return {...s,start,end:day};
  });
}
const dayRoute=(j,d)=>stays(j).filter(s=>s.start<=d&&d<=s.end).map(s=>s.city).join(' → ');
function routeEditor(){
  const j=draft;
  let region=country(j.region);
  let stops=structuredClone(j.stops?.length?j.stops:[{city:'',nights:j.nights}]);
  function draw(){
    const choices=[...new Set([...cities[region],...Object.keys(db.hotels[region]||{})])];
    show('Plan route',`<div class="fields">
      <label class="wide">Destination<select name="country" ${j.lines.length?'disabled':''}>${options(countries,region)}</select></label>
      <div class="wide"><strong>${esc(region)} · Cities & areas</strong>
        <small>Tap in travel order to add stops. Tap again for a return stay, or type any city below.</small>
        <div class="actions blocktop">${choices.map((city,i)=>btn(city,'cityChoice',i)).join('')}</div>
      </div>
      <datalist id="citylist">${options(choices)}</datalist>
      ${stops.map((s,i)=>`<div class="wide stoprow">
        ${field('City '+(i+1),'city'+i,s.city,'text','','Choose or type','list="citylist" maxlength="60" required')}
        ${field('Nights','n'+i,s.nights,'number','','','required')}
        <div class="row">${i?btn('↑','upStop',i):''}${stops.length>1?btn('×','delStop',i):''}</div></div>`).join('')}
      <div class="wide pair">${btn('Add city','addStop','','','plus')}<strong id="routeTotal"></strong></div>
      <small class="wide">Cities are in travel order. Services stay on their current days. Review hotels, airport transfers and flights after changing the route.</small></div>`,()=>{
        read();
        if(stops.some(s=>!s.city||!Number.isInteger(s.nights)||s.nights<1)||total()>365)throw Error('Enter a city and whole nights per stay, up to 365 nights total.');
        if(country(j.region)!==region){
          if(j.lines.length)throw Error('Remove existing services before switching country.');
          Object.assign(j,{base:currency(region),fx:{},markup:'',tax:'',terms:''});
        }
        Object.assign(j,{region,stops,nights:total()});
        closeModal();dirty=true;editor();
      },'Apply route');
    const form=$('modalForm');
    function total(){return stops.reduce((n,s)=>n+s.nights,0)}
    function read(){
      stops.forEach((s,i)=>{
        s.city=form.elements['city'+i].value.trim();
        s.nights=Number(form.elements['n'+i].value);
      });
      $('routeTotal').textContent=total()+' nights';
    }
    $('routeTotal').textContent=total()+' nights';
    form.oninput=e=>{
      read();
      if(e.target.name==='country'){
        region=e.target.value;
        stops=[{city:'',nights:j.nights}];draw();
      }
    };
    form.onclick=e=>{
      const b=e.target.closest('[data-act]');
      if(!b||!['upStop','delStop','addStop','cityChoice'].includes(b.dataset.act))return;
      e.stopPropagation();read();
      const i=Number(b.dataset.id);
      if(b.dataset.act==='upStop')[stops[i-1],stops[i]]=[stops[i],stops[i-1]];
      if(b.dataset.act==='delStop')stops.splice(i,1);
      if(b.dataset.act==='cityChoice'){
        const empty=stops.find(s=>!s.city);
        if(empty)empty.city=choices[i];
        else if(stops.length<40)stops.push({city:choices[i],nights:1});
        else return notify('Maximum 40 stays.');
      }
      if(b.dataset.act==='addStop'){
        if(stops.length>=40)return notify('Maximum 40 stays.');
        stops.push({city:'',nights:1});
      }
      draw();
    };
  }
  draw();
}
function moveService(i,day){
  if(!draft||locked||writer||!draft.lines[i]||!Number.isInteger(day)||day<1||day>draft.nights+1)return;
  draft.lines[i].day=day;
  linesChanged();
}
function bindMoves(){
  let moving=null;
  const box=$('itinerary');
  box.ondragstart=e=>{
    const line=e.target.closest('[data-line]');
    if(!line||locked)return;
    moving=Number(line.dataset.line);
    e.dataTransfer.setData('text/plain',String(moving));
  };
  box.ondragover=e=>{if(moving!==null&&e.target.closest('[data-day]'))e.preventDefault()};
  box.ondrop=e=>{
    const target=e.target.closest('[data-day]');
    if(moving===null||!target)return;
    e.preventDefault();moveService(moving,Number(target.dataset.day));moving=null;
  };
  box.ondragend=()=>{moving=null};
}

const templates=[
  [[1,'kuta','DPS airport → Kuta hotel · Private arrival'],
   [2,'full','Private full-day car · South Bali'],[2,'water','Banana boat, jet ski & flying fish'],[2,'temple','Uluwatu Temple'],[2,'dance','Uluwatu Kecak dance'],
   [3,'full','Private full-day car · North Bali'],[3,'lake','Ulun Danu Temple & Beratan Lake'],[3,'gate','Handara Gate'],[3,'tanah','Tanah Lot'],
   [4,'full','Private full-day car · Kintamani & Ubud'],[4,'view','Kintamani viewpoint'],[4,'rice','Tegalalang rice terraces'],
   [4,'swing','Bali Swing with local lunch'],[4,'move','Kuta hotel → Ubud hotel · Inter-hotel transfer'],[6,'ubud','Ubud hotel → DPS airport · Departure']],
  [[1,'arrive','BKK airport → Pattaya hotel · Private arrival'],[1,'alcazarCar','Alcazar · Return transfer'],[1,'alcazar','Alcazar show · Standard seat'],
   [2,'coral','Coral Island · Shared tour'],[3,'change','Pattaya hotel → Bangkok hotel · Inter-hotel transfer'],
   [3,'city','Bangkok city tour · Private vehicle'],[3,'temples','Golden & Marble Temple tickets'],
   [3,'cruiseCar','Dinner cruise · Return transfer'],[3,'cruise','Bangkok dinner cruise'],
   [4,'safariCar','Safari World · Return transfer'],[4,'safari','Safari World, Marine Park & lunch'],[5,'depart','Bangkok hotel → DMK airport · Departure']],
  [[1,'hkt','Phuket airport → Patong hotel · Arrival'],[2,'phi','Phi Phi speedboat tour · Shared with lunch · NPF optional'],
   [4,'cross','Phuket hotel → Krabi hotel · Inter-hotel transfer'],[5,'four','Krabi four islands · Longtail with lunch · NPF optional'],[6,'kbv','Ao Nang hotel → Krabi airport · Departure']]
];
const blankLine=(day=1)=>({day,qty:1,nights:1,category:'Activity',basis:'Person',name:'',rate:'',child:'',infant:'',currency:currency(draft.region),capacity:0,vehicle:'',label:'',city:'',supplier:'',rateId:'',separate:false,occupancy:''});
let indexedRates,rateIndex;
function getRate(id){
  if(!id)return;
  if(indexedRates!==db.rates){
    indexedRates=db.rates;
    rateIndex=new Map(indexedRates.map(r=>[r.id,r]));
  }
  return rateIndex.get(id);
}
function familyTiger(trip){
  const n=Number(trip.children)||0;
  const ages=String(trip.ages||'').split(',').map(x=>x.trim()).filter(Boolean);
  return Number(trip.infants)>0||n>0&&(ages.length!==n||ages.some(a=>!/^\d{1,2}$/.test(a)||Number(a)<=16||Number(a)>17));
}
const tigerTierSlots=new Set(['hkt-272','hkt-273','hkt-274','hkt-275','hkt-276','hkt-277','hkt-278','hkt-279','hkt-280']);
function tigerTicketRate(r){
  return r.category==='Activity'&&(tigerTierSlots.has(r.slot)||/\b(?:tiger (?:park|kingdom|smallest|small|medium|big|large|giant|newborn)|(?:smallest|small|medium|big|large|giant|newborn) tiger)\b/i.test(r.name||''));
}
function smallestTigerRate(r){
  return r.basis==='Person'&&tigerTicketRate(r)&&(r.slot==='hkt-277'||(!tigerTierSlots.has(r.slot)&&/\bsmallest\b/i.test(r.name)&&!/\b(?:small|medium|big|large|giant|newborn)\b/i.test(r.name)));
}
function familyTigerLabel(name){
  return (/tiger park/i.test(name)?'Tiger Park':'Tiger Kingdom')+' · Smallest tiger ticket';
}
function enforceFamilyTigerLines(){
  if(!draft||locked||!familyTiger(draft)||country(draft.region)!=='Thailand')return;
  draft.lines=draft.lines.map(l=>{
    const r=getRate(l.rateId);
    if(!r||!tigerTicketRate(r))return l;
    const label=familyTigerLabel(l.label||r.name);
    if(smallestTigerRate(r))return {...l,label};
    const date=offset(draft.arrival,l.day-1);
    const candidates=db.rates.filter(x=>smallestTigerRate(x)&&x.supplier===r.supplier&&x.region===r.region&&x.city===r.city);
    const valid=candidates.filter(x=>(!x.start||date&&x.start<=date)&&(!x.end||date&&x.end>=date));
    if(valid.length===1)return {...fromRate(valid[0],l.day,label),qty:l.qty};
    return {...l,name:label,label,rateId:'',rate:'',child:'',infant:'',basis:'Person'};
  });
}
function fromRate(r,day,label=''){
  const {name,child,infant,basis,category,supplier,currency,rate,city}=r;
  if(!label)label=name.replace(/\s*=\s*[\d,]+(\s*\/pax)?/ig,'').replace(/\s*\d{2,}\s*,\s*\d{2,}/g,'').slice(0,220);
  return {...blankLine(day),basis,category,supplier,currency,rate,city,child,infant,name,rateId:r.id,label:label.slice(0,220)};
}
function start(n,useTemplate=true,render=true){
  draft={id:uid(),reference:'',agent:'',contact:'',channel:'B2B',notes:'',follow:'',arrival:'',nights:initialNights[n],adults:2,children:0,infants:0,ages:'',
    stops:useTemplate?[[['Kuta',3],['Ubud',2]],[['Pattaya',2],['Bangkok',2]],[['Phuket',3],['Krabi',2]]][n].map(([city,nights])=>({city,nights})):[],
    region:db.regions[n],base:n===0?'IDR':'THB',fx:{},markup:'',mode:'Percent',tax:'',expires:'',terms:'',lines:[]};
  if(useTemplate){
    for(const [day,slot,label] of templates[n]){
      const rates=db.rates.filter(x=>x.region===draft.region&&x.slot===slot);
      const r=rates.find(x=>x.approved&&x.end>=db.today)||rates[0];
      draft.lines.push(r?fromRate(r,day,label):{...blankLine(day),name:label,category:slot==='move'?'Inter-hotel':'Other',basis:'Unit'});
    }
    draft.terms=['Accommodation and flights excluded. Day 5 at leisure.','Accommodation and flights excluded.','Accommodation and flights excluded. Days 3 and 4 have no sightseeing.'][n];
  }
  if(n===2&&useTemplate)addPhuketParkFees(draft.lines,'');
  draft.region=country(draft.region);
  locked=false;dirty=useTemplate;if(render)editor();
}
const jobEntry=()=>db.jobs.find(x=>x.job.id===draft?.id);
function openJob(id,duplicate=false){
  const entry=db.jobs.find(e=>e.job.id===id);
  if(entry.job.pendingDetails&&active(entry)&&!duplicate){
    const j=entry.job;
    intake(true,{...j,text:j.enquiry,existingId:j.id,mode:'AI Costing',pax:j.paxKnown?paxTotal(j):'',children:j.paxKnown?j.children:'',infants:j.paxKnown?j.infants:''});
    return;
  }
  draft=structuredClone(entry.job);
  if(duplicate||active(entry))draft.region=country(draft.region);
  locked=!duplicate&&!active(entry);
  dirty=duplicate;
  if(duplicate)Object.assign(draft,{id:uid(),reference:'',expires:'',follow:''});
  price=entry.result;
  editor();
}
function editor(){
  nav();window.scrollTo(0,0);
  const j=draft,e=jobEntry();
  const state=e?.status||'New enquiry';
  const actions=(e?btn('Duplicate','duplicate',j.id,'','copy'):'')+
    (locked?(['Approved','Sent','Confirmed'].includes(state)?btn('Guest PDF','quote',j.id,'primary','printer'):'')
    :btn('Save draft','save','','primary','check'));
  $('main').innerHTML=`<div class="row block">${btn(sections[view],'view',view,'subtle','arrow-left')}${statusTag(state)}<small id="dirty">${dirty?'Unsaved changes':''}</small></div>`+
    heading(j.agent||'New enquiry',j.reference||'Trip costing',adminOnly(btn('Teach AI','teach','','','book-open'))+(e&&['Approved','Sent','Confirmed'].includes(state)?btn('Email draft','emailJob',j.id):'')+actions)+workflow(e)+
    `<div class="editor"><div>
    <section class="panel pad"><div class="pair"><h3>Enquiry details</h3>${locked?'':btn('Choose contact','attach')}</div><fieldset id="details" class="fields four" ${locked?'disabled':''}>
    ${field('Guest / agency','agent',j.agent,'text','two','Name required to save','maxlength="110"')}
    ${field('Phone or email','contact',j.contact,'text','two','Contact details')}
    ${agentBy(j.agentId)?`<small class="wide">${esc([agentBy(j.agentId).person,agentBy(j.agentId).email,agentBy(j.agentId).city].filter(Boolean).join(' · '))}</small>`:''}
    ${select('Destination','region',country(j.region),countries,'two')}
    <div class="two"><small>City route</small><b>${esc(j.stops?.length?routeText(j):'')}</b> ${locked?'':btn(j.stops?.length?'Edit route':'Plan route','route')}</div>
    ${select('Business','channel',j.channel,['B2B','B2C'])}
    ${field('Follow-up','follow',j.follow,'date')}
    ${field('Arrival','arrival',j.arrival,'date','two')}
    ${field('Nights','nights',j.nights,'number','','',j.stops?.length?'readonly':'')}
    <label>Departure<span class="blocktop" id="departure">${dateStr(offset(j.arrival,j.nights))}</span></label>
    ${field('Number of pax','pax',paxTotal(j),'number','','Total incl. infants','required')+field('Adults · auto','adults',j.adults,'number','','','readonly')+field('Children','children',j.children,'number')+field('Infants','infants',j.infants,'number')+field('Child ages','ages',j.ages,'text','','e.g. 5, 8')}
    <details class="wide" ${j.enquiry?'open':''}><summary>Original enquiry & transfer preferences</summary>
    <div class="fields blocktop">${select('Source','source',j.source||'',['',...sources])}${requestFields(j)}
    ${field('Internal request','enquiry',j.enquiry,'textarea','wide','','maxlength="12000" rows="4"')}</div></details>
    ${field('Internal notes','notes',j.notes,'textarea','wide','Requirements, hotel preferences or follow-up notes')}
    </fieldset></section>
    <div class="triphead"><h2>Day-wise costing</h2><div class="actions">${locked?'':btn('Hotel','hotel','','','hotel')+btn('Add service','service',1,'primary','plus')}</div></div>
    ${locked?'':`<small>Drag services between days or edit their day number. Add airport transfers and flights separately.</small>
      <div class="actions blocktop">${stays(j).map((s,i)=>btn(s.city+' hotel · '+s.nights+'N','stay',i,'','hotel')).join('')}${btn('Add flight','flight','','','plane')}</div>`}
    <div id="itinerary"></div>
    <section class="panel pad"><h3>Guest quotation</h3><fieldset class="fields" id="terms" ${locked?'disabled':''}>
    ${field('Offer valid until','expires',j.expires,'date')}
    ${field('Inclusions, exclusions & terms','terms',j.terms,'textarea','wide','Only guest-facing notes go here.')}
    </fieldset></section></div>
    <div class="sticky">
    <section class="panel"><div id="totals" aria-live="polite"></div>
    <div class="pad"><fieldset class="fields" id="pricing" ${locked?'disabled':''}>
    ${select('Selling currency','base',j.base,db.currencies,'wide')}<div id="fx" class="fields wide"></div>
    ${select('Markup basis','mode',j.mode,['Percent','Booking','Paying pax'])}
    ${field('Markup','markup',j.markup,'number','','Enter 0 if none')}
    ${field('Total tax / fees in selling currency','tax',j.tax,'number','wide','Optional')}
    </fieldset><div class="rule"></div><div id="review"></div></div></section>
    <div id="progress"></div></div></div>`;
  $('details').querySelector('[name=region]').disabled=locked||!!j.lines.length||!!j.stops?.length;
  if(!locked)for(const id of ['details','pricing','terms'])$(id).oninput=editDraft;
  bindMoves();
  renderFx();
  if(locked){renderPrice(e.result);progress(e)}
  else {renderLines(null);calculate(true)}
}
function renderFx(){
  const used=[...new Set(draft.lines.map(l=>getRate(l.rateId)?.currency||l.currency).filter(c=>c!==draft.base))];
  $('fx').innerHTML=used.map(cur=>field('1 '+cur+' in '+draft.base,'fx_'+cur,draft.fx[cur]||'','number','wide','Enter exchange rate')).join('');
  $('fx').style.display=used.length?'grid':'none';
}
function editDraft({target:t}){
  const k=t.name;
  if(!k)return;
  if(['pax','children','infants'].includes(k)){
    const input=name=>$('details').querySelector('[name='+name+']');
    const counts={pax:input('pax').value,children:input('children').value,infants:input('infants').value};
    try{
      const split=paxCounts(counts);
      if(!split)throw Error('Enter Number of pax.');
      Object.assign(draft,split);input('adults').value=split.adults;
      markChanged();
    }catch(err){
      input('adults').value='';draft.adults=0;dirty=true;price=null;seq++;clearTimeout(timer);
      $('totals').innerHTML='';$('review').innerHTML=banner(err.message);renderLines(null);
    }
    return;
  }
  if(k==='agent'&&agentBy(draft.agentId)?.agency!==t.value)draft.agentId='';
  if(k.startsWith('fx_'))draft.fx[k.slice(3)]=t.value;
  else draft[k]=['nights','adults','children','infants'].includes(k)?Number(t.value):t.value;
  if(k==='mode'){
    draft.markup='';$('pricing').querySelector('[name=markup]').value='';
  }
  if(k==='region'){
    draft.base=currency(draft.region);
    draft.fx={};draft.tax='';draft.markup='';
    for(const name of ['tax','markup'])$('pricing').querySelector('[name='+name+']').value='';
    $('pricing').querySelector('[name=base]').value=draft.base;
  }
  if(k==='base'){
    if(draft.mode!=='Percent'){
      draft.markup='';$('pricing').querySelector('[name=markup]').value='';
    }
    draft.tax='';$('pricing').querySelector('[name=tax]').value='';
    draft.fx={};renderFx();
  }
  $('departure').textContent=dateStr(offset(draft.arrival,draft.nights));
  markChanged();
  if(k==='region')routeEditor();
}
function markChanged(){
  dirty=true;$('dirty').textContent='Unsaved changes';calculate(false);
}
function calculate(immediate){
  enforceFamilyTigerLines();
  const version=++seq;
  clearTimeout(timer);
  $('review').innerHTML='<span class="muted">Calculating…</span>';
  $('totals').innerHTML='<div class="scores">Updating trip costs…</div>';
  price=null;
  timer=setTimeout(async()=>{
    try{
      const res=await request({action:'calculate',job:draft});
      if(version===seq){price=res;renderPrice(res)}
    }catch(e){if(version===seq){$('review').innerHTML=banner(e.message);renderLines(null)}}
  },immediate?0:260);
}
function renderLines(res){
  const j=draft;
  const days=[...new Set([...Array.from({length:Math.max(1,Math.min(j.nights+1,366))},(_,i)=>i+1),...j.lines.map(l=>l.day)])].sort((a,b)=>a-b);
  $('itinerary').innerHTML=days.map(day=>{
    let sum=0,missing=!res;
    const list=j.lines.map((line,i)=>{
      if(line.day!==day)return '';
      const row=res?.rows[i];
      if(row?.amount==null)missing=true;else sum+=Number(row.amount);
      const symbol=({Hotel:'hotel',Airport:'plane',Disposal:'clock',Activity:'ticket'})[line.category]||'map-pin';
      return `<div class="line" draggable="${!locked}" data-line="${i}"><span class="tile">${icon(symbol)}</span><div class="description">
        <b>${esc(row?.name||line.label||line.name)}</b>
        ${!locked&&!row?.included&&(!line.rateId||!getRate(line.rateId))?btn(!line.rate?'Rate required · find rate':'Find rate','match',i,'subtle'):''}
        <small>${esc(line.category)} · ${esc(row?.detail||line.basis)}</small>
        ${row?.issues.length&&!locked?`<div class="issues">${esc(row.issues.join(' · '))}</div>`:''}
        </div><div class="cost">${row?.included?tag('Included','ok'):fmt(row?.amount,j.base)}
        ${row&&row.currency!==j.base&&!row.included?`<small>${fmt(row.net,row.currency)}</small>`:''}</div>
        ${locked?'':`<div class="row">${mini('Edit service','editLine',i,'pencil')}${mini('Remove service','remove',i,'trash-2')}</div>`}</div>`;
    }).join('');
    return `<section class="panel" data-day="${day}"><div class="dayhead"><b>Day ${day} · ${esc(dayRoute(j,day)||country(j.region))}</b><span class="muted">${dateStr(offset(j.arrival,day-1))}</span><span class="spacer"></span>
      <b>${!list?'':missing?'—':fmt(sum,j.base)}</b>${locked?'':mini('Add to day '+day,'service',day,'plus')}</div>
      ${list||'<div class="line muted">At leisure · No services added</div>'}</section>`;
  }).join('');
}
function renderPrice(res){
  const j=draft,c=j.base;
  renderLines(res);
  const estimate=!locked&&j.markup===''&&res.paying>0&&res.rows.length>0&&!res.rows.some(x=>x.amount===null);
  $('totals').innerHTML=estimate?`<div class="scores"><small>Estimated net · before markup</small>
    <div class="price">${fmt(res.subtotal,c)}</div><small>${fmt(Number(res.subtotal)/res.paying,c)} per paying guest · ${res.paying} paying</small></div>`+
    `<div class="pad sums">${Object.entries(res.categories).map(([name,v])=>pair(name,fmt(v,c))).join('')}<small>Review rates and enter markup for selling price.</small></div>`:
    `<div class="scores"><small>${res.ready?'Selling price':'Draft selling price'}</small>
    <div class="price">${fmt(res.selling,c)}</div><small>${fmt(res.perPax,c)} per paying guest · ${res.paying} paying</small></div>
    <div class="pad sums">${Object.entries(res.categories).map(([name,v])=>pair(name,fmt(v,c))).join('')}<div class="rule"></div>
    ${pair(res.rows.some(x=>x.amount===null)?'Known subtotal':'Net cost',fmt(res.subtotal,c))}${pair('Gross profit',fmt(res.profit,c))}
    ${j.tax?pair('Taxes / fees',fmt(j.tax,c)):''}</div>`;
  $('review').innerHTML=locked?tag(jobEntry().status+' · Saved snapshot','ok'):
    (res.ready?banner('Cost checks passed. Review the offer before approval.','ok'):
     banner([...res.errors,...(res.count?[res.count+' service rows need review.']:[])].join(' ')))+
     (res.warnings||[]).map(w=>banner(w)).join('')+btn('Save draft','save','','full')+
     `<button type="button" class="primary full blocktop" data-act="approve" ${res.ready?'':'disabled'}>Review & approve ${icon('arrow-right')}</button>`;
}
const confirmedServices=e=>!!e.operations?.length&&e.operations.every(x=>x.status==='Confirmed');
const costBasis=e=>e.actual||e.result.subtotal;
const finalProfit=e=>booked(e)&&confirmedServices(e)&&e.actual&&
  offset(e.job.arrival,e.job.nights)<=db.today&&Number(e.paid)===Number(e.result.selling)&&
  e.supplierPaid!=null&&e.supplierPaid!==''&&Number(e.supplierPaid)===Number(e.actual)
  ?Number(e.result.selling)-Number(e.job.tax||0)-Number(e.actual):null;
function tripQueue(){
  const groups=[
    ['Enquiries & costing',active],
    ['Quotation & follow-up',quoted],
    ['Operations',e=>booked(e)&&!confirmedServices(e)],
    ['Vouchers & settlement',e=>booked(e)&&confirmedServices(e)&&finalProfit(e)===null],
    ['Final profit',e=>finalProfit(e)!==null]
  ];
  show('Trip workflow','<p>Open a record at its current step. Follow-ups due appear first.</p>'+
    btn('New enquiry','queueStart','','primary')+adminOnly(btn('Profit report','reports'))+
    groups.map(([label,test])=>{
      const entries=db.jobs.filter(test).sort((a,b)=>Number(!!due(b))-Number(!!due(a)));
      return '<div class="rule"></div><h3>'+label+' · '+entries.length+'</h3>'+
        entries.map(e=>'<div class="pair blocktop"><div><b>'+esc(e.job.agent)+'</b><small>'+
          esc(e.job.reference+' · '+routeText(e.job))+'</small></div>'+
          (due(e)?tag('Follow-up due','warn'):finalProfit(e)!==null?tag(fmt(finalProfit(e),e.job.base),'ok'):statusTag(e.status))+
          btn('Open','historyOpen',e.job.id)+'</div>').join('');
    }).join(''),null,'',true);
}
function workflow(e){
  const steps=['Agent & query','Itinerary & rates','Costing & profit','Quotation','Follow-up','Booking','Operations','Voucher & payments','Final profit'];
  const current=!e?1:active(e)?2:e.status==='Approved'?3:e.status==='Sent'?4:
    booked(e)?finalProfit(e)!==null?8:confirmedServices(e)?7:6:-1;
  if(current<0)return '';
  return '<div class="row block" aria-label="Trip progress">'+steps.map((s,i)=>tag((i+1)+' · '+s,i===current?'blue':i<current?'ok':'')).join('')+'</div>';
}
async function updateWork(action,fields){
  const id=draft.id;
  await write({action,id,...fields});
  openJob(id);notify('Record updated.');
}
function followUp(){
  show('Quotation follow-up',field('Next contact','follow',draft.follow,'date')+
    field('Internal note','note','','textarea','wide','Agent response or next action','maxlength="500"')+
    '<small>Clear the date and add a note to finish follow-up. No message is sent.</small>',
    f=>updateWork('followUp',f),'Save follow-up');
}
function operations(){
  const e=jobEntry(),rows=e.result.rows;
  show('Service operations',pair('Quoted net',fmt(e.result.subtotal,draft.base))+
    rows.map((r,i)=>{
      const op=e.operations?.[i]||{status:e.supplierStatus};
      return '<div class="rule"></div><b>Day '+r.day+' · '+esc(r.name)+'</b><small>'+
        esc(dateStr(offset(draft.arrival,r.day-1))+' · '+(draft.lines[i].supplier||r.category))+'</small><div class="fields">'+
        select('Supplier status','s'+i,op.status,['Pending','Requested','Confirmed'])+
        field('Internal reference','r'+i,op.ref,'text','','','maxlength="120"')+'</div>';
    }).join('')+'<div class="rule"></div>'+
    field('Actual total supplier cost ('+draft.base+')','actual',e.actual||'','number','','Leave blank until verified')+
    '<small>Enter the full trip cost, including extras. Internal references stay off the guest voucher.</small>',
    f=>updateWork('operations',{actual:f.actual,operations:rows.map((_,i)=>({status:f['s'+i],ref:f['r'+i]}))}),'Save operations',true);
}
async function voucher(){
  const q=await request({action:'voucher',id:draft.id});
  show('Guest voucher',quoteDoc(q,true)+'<div class="foot">'+btn('Email voucher','emailVoucher',draft.id)+btn('Print / Save PDF','print','','primary','printer')+'</div>',null,'',true);
}
function progress(e){
  const st=e.status;
  $('progress').innerHTML=`<div class="panel pad"><h3>${st==='Confirmed'?'Booking details':'Next steps'}</h3>
    ${st==='Confirmed'?`<div class="sums">${pair('Supplier',e.supplierStatus)+pair('Reference',e.bookingRef||'—')+pair('Received',fmt(e.paid,draft.base))+pair('Balance',fmt(e.result.selling-e.paid,draft.base))}</div>`:''}
    ${booked(e)?pair('Supplier balance',e.supplierPaid==null||e.supplierPaid===''?'Unknown':fmt(costBasis(e)-e.supplierPaid,draft.base))+
      pair('Final gross profit',finalProfit(e)===null?'Pending':fmt(finalProfit(e),draft.base))+
      '<small>Final after departure, all services confirmed, actual cost recorded and balances settled.</small>':''}
    <div class="row blocktop">${quoted(e)?btn('Follow-up','followUp'):''}
    ${booked(e)?btn('Operations','operations','','primary')+(confirmedServices(e)?btn('Guest voucher','voucher'):''):''}
    ${st==='Approved'?btn('Mark as sent','sent'):''}
    ${['Approved','Sent','Confirmed'].includes(st)?btn(st==='Confirmed'?'Record payment / update':'Confirm booking','booking','','primary'):''}
    ${['Closed','Cancelled'].includes(st)?'':btn(st==='Confirmed'?'Cancel booking':'Close enquiry','closeCase','','subtle danger')}</div>
    <ul class="steps">${e.history.map(([s,d])=>`<li>${pair(s,dateStr(d))}</li>`).join('')}</ul></div>`;
}


const tariffState=r=>r.end&&r.end<db.today?'Expired':r.start&&r.start>db.today?'Upcoming':!r.approved&&r.note?.includes('Conflicting duplicate')?'Conflict':'Active';
const tariffLabel=r=>tag(tariffState(r),({Active:'ok',Conflict:'warn',Expired:'warn',Upcoming:'blue'})[tariffState(r)]);
function ratePrice(r){
  return r.fleet.length?r.fleet.map(v=>esc(v.name)+' · '+fmt(v.rate,r.currency)).join('<br>'):
    `${fmt(r.rate,r.currency)}${r.basis==='Person'?`<small>Child ${fmt(r.child===''?null:r.child,r.currency)}</small>`:''}`;
}
// Limit manual picking to the selected Thai travel areas, not the whole country.
function thaiRateArea(city){
  const c=String(city||'').toLowerCase().trim();
  if(/\b(bangkok|pattaya|bkk|dmk|suvarnabhumi|don mueang|jomtien|ch[a-z]*on buri|chonburi)\b/.test(c))return 'Bangkok & Pattaya';
  if(/\b(phuket|krabi|patong|kata|karon|ao nang|khao lak|khaolak|phi phi|koh lanta|hkt|kbv)\b/.test(c))return 'Phuket & Krabi';
  return c;
}
function rateInTrip(rate,trip){
  const region=country(trip.region);
  if(country(rate.region)!==region)return false;
  if(region!=='Thailand')return true;
  const areas=new Set((trip.stops||[]).map(s=>thaiRateArea(s.city)).filter(Boolean));
  if(!areas.size&&trip.region!=='Thailand')areas.add(trip.region);
  if(!areas.size)return true;
  if(rate.region!=='Thailand')return areas.has(rate.region);
  const area=thaiRateArea(rate.city);
  // General Thailand tariffs are relevant unless tagged to an unrelated area.
  if(!area||['thailand','all','all cities','nationwide','all thailand'].includes(area))return true;
  return areas.has(area);
}
function rateRows(picking=false){
  const val=id=>$(id)?.value||'';
  const q=val('query').trim().toLowerCase(),region=picking?draft.region:val('regionFilter');
  const kind=val('kind'),approval=val('approval');
  const rows=db.rates.filter(x=>
    (!region||region==='All destinations'||(picking?rateInTrip(x,draft):x.region===region))&&
    (kind==='All services'||x.category===kind)&&
    (!picking||country(draft.region)!=='Thailand'||!familyTiger(draft)||!tigerTicketRate(x)||smallestTigerRate(x))&&
    (!picking||!hotelStay||(x.category==='Hotel'&&x.city?.toLowerCase()===hotelStay.city.toLowerCase()&&
      (!x.start||x.start<=offset(draft.arrival,cartDay-1))&&(!x.end||x.end>=offset(draft.arrival,cartDay-1))&&
      (!x.bookingStart||x.bookingStart<=db.today)&&(!x.bookingEnd||x.bookingEnd>=db.today)))&&
    (approval==='All states'||tariffState(x)===approval)&&
    (!q||[x.name,x.supplier,x.city,x.source,x.region].join(' ').toLowerCase().includes(q)));
  const editable=!picking&&isAdmin();
  const ids=rows.map(x=>x.id);
  $('matches').textContent=rows.length+' matching rates';
  $('rateList').innerHTML=makeTable([...(editable?['Select']:[]),'Service','Rate / basis','Validity',''],rows.map(r=>
    `<tr>${!editable?'':`<td><input type="checkbox" aria-label="Select rate" data-rate="${r.id}" ${selected.has(r.id)?'checked':''}></td>`}
    <td><span class="rate-title"><b>${esc(r.name)}</b></span><small>${esc(r.region)} · ${esc(r.category)} · ${esc(r.supplier)}</small>
    <small>${esc(r.source)}</small></td>
    <td class="nowrap">${ratePrice(r)}<small>${esc(r.basis)}</small></td>
    <td>${tariffLabel(r)}${r.start||r.end?`<small>${dateStr(r.start)} – ${dateStr(r.end)}</small>`:''}</td>
    <td>${picking?btn('Select','pick',r.id):adminOnly(mini('Edit rate','rateEdit',r.id,'pencil'))}</td></tr>`).join(''),'No matching rates');
  if(editable){
    $('markAll').checked=!!ids.length&&ids.every(id=>selected.has(id));
    $('markAll').onchange=()=>{for(const id of ids)$('markAll').checked?selected.add(id):selected.delete(id);rateRows()};
    for(const el of $('rateList').querySelectorAll('input[data-rate]'))el.onchange=()=>{
      el.checked?selected.add(el.dataset.rate):selected.delete(el.dataset.rate);
      $('markAll').checked=ids.every(id=>selected.has(id));counter();
    };
    counter();
  }
}
function counter(){
  $('rateBtn').disabled=!selected.size;
  $('rateBtn').textContent='Set validity ('+selected.size+')';
}
function rateGrid(pick){
  return `<div class="toolbar">${search('query','Find service, supplier or city')}
    ${pick?'':ctrl('All destinations','regionFilter',db.regions)}
    ${ctrl('All services','kind',kinds)}${ctrl('All states','approval',['Active','Upcoming','Expired','Conflict'])}</div>
    <div class="pair" style="padding:0 20px 14px">${pick||!isAdmin()?'':`<label class="check"><input type="checkbox" id="markAll">Select filtered</label>`}
    <small id="matches"></small>${pick||!isAdmin()?'':`<button class="primary" id="rateBtn" data-act="review"></button>`}</div>
    <div id="rateList" class="${pick?'scroll pick':''}"></div>`;
}
function bindGrid(pick){
  for(const key of ['query','regionFilter','kind','approval'])if($(key))$(key).oninput=()=>rateRows(pick);
  rateRows(pick);
}
function ratesPage(){
  selected.clear();
  $('main').innerHTML=heading('Supplier rates',db.rates.length+' services',
    adminOnly(btn('Import Excel','import','','','upload')+btn('Add rate','rateNew','','primary','plus')))+(!isAdmin()?banner('Supplier catalogue is read-only for staff. Contact an administrator to update prices.','ok'):'')+
    `<section class="panel">${rateGrid(false)}</section>`;
  bindGrid(false);
}
function reviewRates(){
  const items=db.rates.filter(x=>selected.has(x.id));
  const cur=items[0].currency;
  if(items.some(r=>r.currency!==cur))return notify('Choose one currency at a time.');
  show('Set validity for '+items.length+' rates',`${banner('Confirm the supplier, dates, currency and all prices below. Only use a new validity window if reconfirmed by the supplier.')}
    <div class="scroll pick">${makeTable(['Service','Price','Supplier'],items.map(x=>`<tr><td>${esc(x.name)}<small>${esc(x.note)}</small></td><td class="nowrap">${ratePrice(x)}</td><td>${esc(x.supplier)}</td></tr>`).join(''))}</div>
    <div class="fields blocktop">${field('Valid from','start','','date','','','required')+field('Valid through','end','','date','','','required')}</div>
    <div class="blocktop">${check('I verified these '+cur+' rates and dates with the supplier.','verified')}</div>`,async f=>{
      if(!f.verified)throw Error('Confirm supplier review before approval.');
      await write({action:'approveRates',ids:[...selected],start:f.start,end:f.end,currency:cur,confirmed:true});
      ratesPage();notify('Rate validity saved.');
    },'Save validity',true);
}
function importRates(){
  show('Import supplier rates',`<div class="fields">${field('Supplier','supplier','','text','wide','Supplier name','required maxlength="100"')}
    <label class="wide">Excel workbook<input type="file" accept=".xlsx" id="workbook" required></label></div>
    <p class="hint blocktop">Supports Bali, Thailand and Vietnam/Cambodia TSA sheet layouts. Only unambiguous tariffs are imported. Imports numeric values and cached Excel results. Recalculate and save in Excel first. Review skipped rows manually.</p>
    <details class="blocktop"><summary>Custom Excel layout</summary><p class="hint">Use a sheet named Rates with a header row, then columns A–K in this order.</p>
    <p class="hint">Destination, City, Service, Category, Basis, Currency, Price, Child, Infant, Vehicle capacity, Notes.</p><p class="hint">Hotel contracts also require columns L–R: Stay from, Stay through, Contract source, Booking from (optional), Booking through (optional), Maximum rooms, Market. Use YYYY-MM-DD text dates and split seasonal rates into separate rows.</p>
    <p class="hint">Destinations · ${db.regions.map(esc).join(' / ')}<br>Categories · ${kinds.join(' / ')}<br>Bases · ${bases.join(' / ')}</p></details>`,
    async f=>{
      const file=$('workbook').files[0];
      if(!file||file.size>4000000)throw Error('Choose an .xlsx file up to 4 MB.');
      const data=await request({supplier:f.supplier},file);
      preview=data.rates;
      const diff=r=>{const old=getRate(r.id);return old?ratePrice(old):'New service'};
      show('Compare supplier prices',banner('Review the import. Unchanged entries are skipped. New rates are available for costing immediately. Conflicting matches must be resolved; existing quotations are unchanged.','ok')+
        `<div class="scroll pick">${makeTable(['Service','Current','Incoming'],preview.map(r=>`<tr><td>${esc(r.name)}<small>${esc(r.source)}</small>${r.start?`<small>${dateStr(r.start)} – ${dateStr(r.end)}</small>`:''}</td><td>${diff(r)}</td><td>${ratePrice(r)}</td></tr>`).join(''))}</div>
        ${data.skipped.length?`<details class="blocktop"><summary>${data.skipped.length} rows for manual review</summary>${data.skipped.map(s=>`<small>${esc(s)}</small>`).join('')}</details>`:''}`,
        async()=>{const old=db.rates.length;await write({action:'importRates',rates:preview});ratesPage();notify((db.rates.length-old)+' rates imported.')},'Import rates',true);
    },'Preview changes');
}


let replaceIndex=-1,hotelStay=null;
function picker(day,index=-1,stay=null){
  hotelStay=stay;
  replaceIndex=index;
  cartDay=day;
  show('Add to day '+day,`<div class="pair"><strong>${esc(dayRoute(draft,day)||country(draft.region))}</strong>${btn('Enter manually','manual',day,'','plus')}</div><div class="ratebox">${rateGrid(true)}</div>`,null,'',true);
  if(stay)$('kind').value='Hotel';
  bindGrid(true);
}
function priceFields(item){
  const nameList=item.category==='Hotel'?'list="hotels"':'';
  const hotels=Object.values(db.hotels[country(item.region||draft?.region)]||{}).flat();
  const pax=item.basis==='Person';
  return field('Service / hotel','name',item.name,'text','wide','Name shown on quotation',nameList+' maxlength="300" required')+
    `<datalist id="hotels">${hotels.map(h=>`<option value="${esc(h)}"></option>`).join('')}</datalist>`+
    field('Supplier','supplier',item.supplier,'text','','Internal')+field('City or zone','city',item.city)+
    select('Category','category',item.category,kinds)+select('Pricing basis','basis',item.basis,bases)+
    select('Currency','currency',item.currency,db.currencies)+
    (item.basis==='Vehicle'&&item.fleet?.length?'':field(pax?'Adult price':'Unit price','rate',item.rate,'number','','Enter price'))+
    (pax?field('Child price','child',item.child,'number')+field('Infant price','infant',item.infant,'number'):'');
}
function editRate(r){
  const hasFleet=r.basis==='Vehicle';
  if(hasFleet&&!r.fleet.length)r.fleet=[{name:'Car',capacity:0,rate:r.rate}];
  const options=hasFleet?r.fleet.map((v,i)=>field('Vehicle','v'+i,v.name)+field('Capacity','c'+i,v.capacity,'number')+
    field('Per vehicle','p'+i,v.rate,'number')).join(''):'';
  show('Supplier rate',`${r.approved?banner('Saving will create a new rate version. Existing approved quotations remain unchanged.','ok'):''}
    <div class="fields">${select('Destination','region',r.region,db.regions,'wide')+priceFields(r)}
    ${field('Min. paying pax','minimum',r.minimum,'number')}
    ${r.category==='Hotel'?field('Stay from','start',r.start||'','date','','','required')+field('Stay through','end',r.end||'','date','','','required'):''}
    ${hasFleet?`<div class="wide fields three">${options}</div>`:''}
    ${field('Conditions (internal)','note',r.note,'textarea','wide')}
    <div class="wide hint">${esc(r.source)}</div></div>`,async f=>{
      readRate(f);await write({action:'editRate',rates:[r]});ratesPage();notify('Rate saved.');
    },'Save rate');
  function readRate(f){
    for(const k of ['name','supplier','basis','currency','region','category','city','note','rate','child','infant','minimum','start','end'])if(k in f)r[k]=f[k];
    r.fleet=hasFleet&&f.basis==='Vehicle'?r.fleet.map((_,i)=>({name:f['v'+i],capacity:+f['c'+i],rate:f['p'+i]})):[];
  }
  $('modalForm').onchange=({target:t})=>{
    if(['basis','category'].includes(t.name)){
      const f=Object.fromEntries(new FormData($('modalForm')));
      if(t.name==='category')f.basis=defaultBasis(t.value);
      readRate(f);editRate(r);
    }
  };
}
function defaultBasis(c){
  return c==='Hotel'?'Room/night':['Airport','Transfer','Disposal','Inter-hotel'].includes(c)?'Vehicle':['Meal','Activity'].includes(c)?'Person':'Unit';
}
function splitHotelStay(item,rate,arrival,rates,today){
  if(!rate||rate.category!=='Hotel'||!rate.start||!rate.end)return [item];
  if(!arrival)throw Error('Select the arrival date for hotel pricing.');
  const candidates=rates.filter(r=>r.category==='Hotel'&&r.name===rate.name&&r.supplier===rate.supplier&&r.city===rate.city&&r.currency===rate.currency&&
    r.source===rate.source&&r.start&&r.end&&(!r.bookingStart||r.bookingStart<=today)&&(!r.bookingEnd||r.bookingEnd>=today));
  const parts=[];
  for(let i=0;i<item.nights;i++){
    const day=item.day+i,d=offset(arrival,day-1);
    const same=candidates.filter(r=>r.start<=d&&r.end>=d);
    if(same.length!==1)throw Error('No unique hotel contract rate for '+dateStr(d)+'. Check season, stop sale or updated contract.');
    const r=same[0],prev=parts[parts.length-1];
    if(prev&&prev.rateId===r.id)prev.nights++;
    else parts.push({...item,day,nights:1,rateId:r.id,rate:r.rate});
  }
  return parts;
}
function editLine(item,idx=-1){
  editIndex=idx;
  const rate=getRate(item.rateId),basis=rate?.basis||item.basis;
  const modes=rate?.fleet?.map(v=>v.name)||[];
  const manualVehicle=!rate||rate.fleet.some(v=>!v.capacity);
  const unitPickup=rate?.category==='Transfer'&&basis==='Unit'&&(/verify capacity/i.test(rate.note)||/private pickup and drop/i.test(rate.name));
  const thaiPickup=unitPickup&&rate.region==='Bangkok & Pattaya'&&country(draft.region)==='Thailand';
  const linked=rate?`<div class="wide"><strong>${esc(rate.name)}</strong><small>${esc(rate.supplier)} · ${esc(rate.source)} · ${esc(rate.basis)}</small>
      <div class="pair blocktop"><b>${ratePrice(rate)}</b>${tariffLabel(rate)}</div><small>${esc(rate.note)}</small>
      ${rate.approved?`<small>${dateStr(rate.start)} – ${dateStr(rate.end)}</small>`:''}</div>
      ${field('Guest-facing description','label',item.label||rate.name.slice(0,220),'text','wide','','maxlength="220" required')}`:priceFields(item);
  show((idx<0?'Add ':'Edit ')+(item.category==='Hotel'?'hotel':'service'),
    `<div class="fields">${linked}
    ${rate&&item.category==='Hotel'?field('Stay city','city',item.city||rate.city):''}
    ${field('Day','day',item.day,'number','','','required')}
    ${field(basis==='Room/night'?'Rooms':(basis==='Vehicle'||unitPickup)?'Minimum vehicles':'Quantity','qty',item.qty,'number','','','required')}
    ${basis==='Room/night'?field('Nights','nights',item.nights,'number')+field('Room type & occupancy','occupancy',item.occupancy,'text','','Deluxe · 2 adults') :''}
    ${basis==='Vehicle'?(rate?select('Vehicle','vehicle',item.vehicle||'Auto',['Auto',...modes]):field('Vehicle','vehicle',item.vehicle,'text','','Private car')) +
      (manualVehicle?field('Seats per vehicle','capacity',item.capacity||'','number','','Confirm seats'):'')+
      `<p class="wide hint">All guests including infants count towards seats. Bangkok/Pattaya Auto: Sedan 1–3, SUV 4, Van 5–10. Phuket/Krabi Auto: Sedan 1–2, Van 3–8; SUV on request. Check luggage space; increase minimum vehicles if needed.</p>`:''}
    ${unitPickup?field(thaiPickup?'Seats per pickup vehicle (optional override)':'Seats per pickup vehicle','capacity',item.capacity||'','number','wide',thaiPickup?'Auto: Sedan / Innova / Van combination':'Confirm supplier vehicle seats for larger groups'):''}
    ${thaiPickup?'<p class="wide hint">Auto uses the Thailand vehicle mix and the same pickup tariff per vehicle. Leave seats blank for automatic selection.</p>':''}
    ${draft.region==='Bali'&&item.category==='Inter-hotel'?`<div class="wide">${check('Separate transfer outside disposal','separate',item.separate)}<small>Within a same-day disposal, the hotel move is included automatically. Confirm route and hours.</small></div>`:''}
    </div>`,f=>{
      readLine(f);
      if(item.day<1||item.day>draft.nights+1||!Number.isInteger(item.day)||!Number.isInteger(item.qty)||item.qty<1)throw Error('Check day and quantity.');
      const parts=splitHotelStay(item,rate,draft.arrival,db.rates,db.today);
      if(editIndex<0)draft.lines.push(...parts);else draft.lines.splice(editIndex,1,...parts);
      if(item.category==='Flight')draft.terms=draft.terms.replace('Accommodation and flights excluded.','Accommodation excluded.').replace('Accommodation, flights and','Accommodation and').replace('Flights excluded.','').replace('Flights and Krabi','Krabi');
      if(item.category==='Hotel')draft.terms=draft.terms.replace('Accommodation excluded.','').replace('Accommodation and Krabi','Krabi').replace('Accommodation and flights excluded.','Flights excluded.').replace('Accommodation, flights and','Flights and');
      closeModal();linesChanged();
    },idx<0?'Add to trip':'Save service');
  function readLine(f){
    for(const k of Object.keys(item)){
      if(k in f)item[k]=['day','qty','nights','capacity'].includes(k)?Number(f[k]):f[k];
    }
    if(item.vehicle==='Auto')item.vehicle='';
    item.separate=!!f.separate;
  }
  $('modalForm').onchange=({target:t})=>{
    if(!['basis','category'].includes(t.name))return;
    readLine(Object.fromEntries(new FormData($('modalForm'))));
    if(t.name==='category')item.basis=defaultBasis(item.category);
    editLine(item,idx);
  };
}
function linesChanged(){
  $('details').querySelector('[name=region]').disabled=!!draft.lines.length||!!draft.stops?.length;
  $('terms').querySelector('[name=terms]').value=draft.terms;
  renderLines(null);renderFx();markChanged();
}
async function save(approval=false){
  if(!draft.adults)throw Error('Check Number of pax before saving.');
  const status=approval?'Approved':draft.lines.length?'Costing':'Enquiry';
  const {focus}=await write({action:'save',job:draft,status,confirmed:approval});
  openJob(focus);notify(approval?'Quotation approved. Guest PDF is ready to print.':'Saved to CRM.');
}
function approve(){
  if(!price?.ready)return;
  const stays=draft.lines.filter(l=>l.category==='Hotel');
  const nights=new Set(stays.flatMap(l=>Array.from({length:l.nights},(_,i)=>l.day+i)));
  const reminder=stays.length&&nights.size<draft.nights?banner('Only '+nights.size+' of '+draft.nights+' nights have hotels. Verify this is an intentional partial stay.'):'';
  show('Approve guest quotation',transferWarning(draft.lines)+reminder+`<div class="sums">${pair('Guest / agent',draft.agent)+pair('Total selling price',fmt(price.selling,draft.base))}</div>
    <ol class="steps">${price.rows.slice().sort((a,b)=>a.day-b.day).map(r=>`<li>Day ${r.day} · ${esc(r.name)}</li>`).join('')}</ol>
    <p class="hint blocktop">${esc(draft.terms)}</p><div class="blocktop">${check('I verified all prices, transfers, vehicle limits, hotel nights, applicable fees and guest-facing text. Lock this quote.','verify')}</div>`,
    f=>{if(!f.verify)throw Error('Review and confirm the offer first.');return save(true)},'Approve & lock');
}
function quoteDoc(q,isVoucher=false){
  const last=offset(q.arrival,q.nights);
  let days='';
  for(let day=1;day<=q.nights+1;day++){
    const items=q.days.filter(x=>x.day===day);
    days+=`<div class="printday"><b>Day ${day} · ${dateStr(offset(q.arrival,day-1))}</b>
      <ul>${items.map(line=>`<li>${esc(line.text)}</li>`).join('')||'<li>At leisure</li>'}</ul></div>`;
  }
  return `<article class="printpage"><div class="printbrand">${document.querySelector('.logo').innerHTML}<div>Beyond Destinations</div></div>
    <div class="pair"><h1>${isVoucher?'Service voucher · ':''}${esc(q.region)}</h1><b>${esc(q.reference)}</b></div>
    ${q.route?`<b>${esc(q.route)}</b>`:''}<p class="blocktop">${isVoucher?'Booking contact':'Prepared for'} <b>${esc(q.agent)}</b><br>${dateStr(q.arrival)} – ${dateStr(last)} · ${q.nights} nights · ${paxTotal(q)} pax · ${q.adults} adults${q.children?' · '+q.children+' children':''}${q.infants?' · '+q.infants+' infants':''}</p>
    ${isVoucher?'<small>Confirmed services</small>':`<small class="block">Issued ${dateStr(q.approved)}${q.expires?' · Valid through '+dateStr(q.expires):''}</small>`}
    ${days}${isVoucher?'':`<div class="printtotal">${pair('Package total',fmt(q.total,q.base))}</div>`}
    ${q.terms?`<h3>Trip notes</h3><p class="blocktop">${esc(q.terms)}</p>`:''}</article>`;
}
async function quote(id){
  const q=await request({action:'quote',id}),doc=quoteDoc(q);
  show('Guest quotation',doc+`<details><summary>WhatsApp text · review before sharing</summary><textarea readonly rows="9" style="width:100%">${esc(guestMessage(q))}</textarea></details><div class="foot">${btn('Email quotation','emailQuote',id)+btn('Print / Save PDF','print','','primary','printer')}</div>`,null,'',true);
}
async function stage(status,extra={}){
  await write({action:'status',id:draft.id,status,...extra});
  openJob(draft.id);notify('Record updated.');
}
function booking(){
  const rec=jobEntry();
  show('Booking & payment',`<div class="block">${pair('Trip total',fmt(price.selling,draft.base))}</div><div class="fields">
    ${field('Total received ('+draft.base+')','paid',rec.paid,'number')+ (rec.operations?.length?pair('Supplier · edit in Operations',rec.supplierStatus):select('Supplier','supplierStatus',rec.supplierStatus,['Pending','Requested','Confirmed']))}
    ${pair('Supplier cost',fmt(costBasis(rec),draft.base))}
    ${field('Total paid to suppliers ('+draft.base+')','supplierPaid',rec.supplierPaid??'','number','wide','Leave blank if unknown')}
    ${field('Supplier confirmation / reference','bookingRef',rec.bookingRef,'text','wide')}
    <p class="hint wide">Record payments already received. This will not charge the guest.</p></div>`,
    f=>stage('Confirmed',f),'Save booking');
}


async function staffReport(filters={}){
  if(!isAdmin())return;
  const params=new URLSearchParams({start:filters.start||db.today.slice(0,7)+'-01',end:filters.end||db.today});
  const res=await fetch('/studio/crm/staff-report?'+params,{cache:'no-store'});
  const data=await res.json();
  if(!res.ok)throw Error(data.error||'Could not load staff report.');
  const selected=filters.staff||'', rows=data.rows.filter(r=>!selected||r.id===selected);
  const stamp=s=>s?new Date(s).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}):'—';
  const exportParams=new URLSearchParams(params);exportParams.set('staff',selected);
  const range='<div class="fields">'+field('From','start',data.start,'date','','','required')+field('To','end',data.end,'date','','','required')+
    '<label class="wide">Staff<select name="staff"><option value="">All users</option>'+data.rows.map(r=>'<option value="'+esc(r.id)+'" '+(selected===r.id?'selected':'')+'>'+esc(r.name)+'</option>').join('')+'</select></label></div>';
  show('Staff performance',range+'<p class="hint">Activity counts are unique cases per user in the selected dates. Confirmed booking values follow the user who first confirmed. Historical records without a user remain unassigned. Times are IST; last login is recent service-session history only.</p>'+
    '<a class="btn" href="/studio/crm/staff-report/export?'+esc(exportParams.toString())+'">Export Excel-compatible CSV</a>'+
    makeTable(['Staff','Enquiries','Costings','Quotes','Sent','Confirmed','Follow-ups','Open follow-ups','Operations','Vouchers','Cancelled','Last activity','Last login'],rows.map(r=>'<tr><td>'+esc(r.name)+(r.active===false?' (inactive)':'')+'</td>'+[r.enquiries,r.costings,r.quotations,r.sent,r.confirmed,r.followUps,r.openFollowUps,r.operations,r.vouchers,r.cancelled,stamp(r.lastActivity),stamp(r.lastLogin)].map(v=>'<td>'+esc(v)+'</td>').join('')+'</tr>').join(''),'No recorded activity')+
    '<h3>Sales and profit</h3><p>CRM and voucher register are separate to avoid double counting. Currencies are not combined.</p>'+
    makeTable(['Staff','Source','Sales','Purchase','Profit'],rows.flatMap(r=>r.money.map(m=>'<tr><td>'+esc(r.name)+'</td><td>'+esc(m.source)+'</td><td>'+fmt(m.sales,m.currency)+'</td><td>'+fmt(m.cost,m.currency)+'</td><td>'+fmt(m.profit,m.currency)+'</td></tr>')).join(''),'No confirmed sales in these dates')+
    '<h3>Activity history</h3><p>Latest 500 dated records across users.</p>'+
    makeTable(['Staff','Time','Activity','Reference'],data.activity.filter(e=>!selected||e.id===selected).map(e=>'<tr><td>'+esc(e.name)+'</td><td>'+esc(stamp(e.date))+'</td><td>'+esc(e.action)+'</td><td>'+esc(e.reference)+'</td></tr>').join(''),'No activity in these dates'),staffReport,'Apply filters',true);
}
function reports(){
  const groups=new Map();
  for(const e of db.jobs.filter(booked)){
    const {job,result,paid,supplierPaid}=e;
    const region=country(job.region),cur=job.base,k=region+cur;
    if(!groups.has(k))groups.set(k,{region,cur,count:0,sales:0,profit:0,due:0,payable:0,unknown:0});
    const g=groups.get(k);
    g.count++;
    g.sales+=Number(result.selling);
    g.profit+=Number(result.profit);
    g.due+=result.selling-paid;
    if(supplierPaid==null||supplierPaid==='')g.unknown++;
    else g.payable+=costBasis(e)-supplierPaid;
  }
  show('Booking report',`<p>Confirmed bookings grouped by destination and selling currency. Gross profit is the quoted markup. Supplier balances use actual cost when recorded, otherwise quoted net.</p>`+
    makeTable(['Destination','Bookings','Sales','Gross profit','To collect','Supplier balance'],Array.from(groups.values(),g=>`<tr><td>${esc(g.region)}</td><td>${g.count}</td>
    <td>${fmt(g.sales,g.cur)}</td><td>${fmt(g.profit,g.cur)}</td><td>${fmt(g.due,g.cur)}</td>
    <td>${g.unknown?esc(g.unknown+' payment records missing'):fmt(g.payable,g.cur)}</td></tr>`).join(''),'No confirmed bookings yet')+
    '<h3>Final profit by booking</h3><p>Sales less taxes / fees and actual supplier costs. Pending until the trip ends, services are confirmed and both balances are settled.</p>'+
    makeTable(['Reference','Agent','Actual cost','Final gross profit'],db.jobs.filter(booked).map(e=>
      '<tr><td>'+esc(e.job.reference)+'</td><td>'+esc(e.job.agent)+'</td><td>'+(e.actual?fmt(e.actual,e.job.base):'Pending')+'</td><td>'+(finalProfit(e)===null?'Pending':fmt(finalProfit(e),e.job.base))+'</td></tr>').join(''),'No bookings'),null,'',true);
}
function guestMessage(q){
  return [q.reference+' · '+(q.route||q.region),dateStr(q.arrival)+' – '+dateStr(offset(q.arrival,q.nights)),
    paxTotal(q)+' pax · '+q.adults+' adults · '+q.children+' children · '+q.infants+' infants',
    ...q.days.slice().sort((a,b)=>a.day-b.day).map(x=>'Day '+x.day+' · '+x.text),
    'Package total '+fmt(q.total,q.base),q.expires?'Valid through '+dateStr(q.expires):'',q.terms].filter(Boolean).join('\n');
}

// Build email drafts only from approved guest-facing records, never internal
// costs, margin, notes or payment balances.
function emailContent(q,kind){
  const route=q.route||q.region,ref=q.reference,date=dateStr(q.arrival)+' – '+dateStr(offset(q.arrival,q.nights));
  const greeting='Dear Team,\n\nGreetings!\n\n';
  const closing='\n\nBest regards,\nReservations Team\nWanderNest DMC';
  let subject,body;
  if(kind==='Quotation'){
    subject='Quotation | '+route+' | '+ref;
    body='Please review the following travel proposal.\n\n'+guestMessage(q)+'\n\nPlease let us know if you require any changes.';
  }else if(kind==='Follow-up'){
    subject='Follow-up | '+route+' | '+ref;
    body='We are following up on our travel proposal for '+route+' ('+date+'), reference '+ref+'.\n\nPlease let us know if you have any questions or would like us to proceed.';
  }else if(kind==='Booking update'||kind==='Booking confirmation'){
    subject=kind+' | '+route+' | '+ref;
    body=(kind==='Booking confirmation'?'Your travel services have been confirmed':'Your booking has been recorded')+' for '+route+' ('+date+'), reference '+ref+', for '+paxTotal(q)+' guests.\n\n'+(kind==='Booking confirmation'?'Please review your service voucher separately for the confirmed itinerary.':'We will share the service voucher once supplier confirmations are complete.');
  }else{
    subject='Service voucher | '+route+' | '+ref;
    body='Please review the confirmed travel services below.\n\n'+[ref+' · '+route,date,paxTotal(q)+' pax',...q.days.slice().sort((a,b)=>a.day-b.day).map(x=>'Day '+x.day+' · '+x.text)].join('\n')+'\n\nPlease let us know if any details need clarification.';
  }
  return {subject,body:greeting+body+closing};
}
function emailEditor(message={},kinds=[],choose=null){
  show('Company Gmail draft',`<p class="hint">From: ${esc(COMPANY_GMAIL)} · Review recipient, subject and message. Nothing is sent by CRM. Sign in to the company Gmail account and check the From address before sending.</p><div class="fields">
    ${kinds.length>1?select('Draft type','kind',message.kind,kinds,'wide'):''}
    ${field('Recipient','to',message.to||'','email','wide','','required maxlength="254"')}
    ${field('Subject','subject',message.subject||'','text','wide','','required maxlength="200"')}
    ${field('Message','body',message.body||'','textarea','wide','','required rows="12"')}
    <p class="wide hint">If needed, download or print the PDF from the quotation/voucher screen and attach it manually in Gmail.</p>
    <div class="wide actions">${btn('Copy message','emailCopy')}${btn('Open Gmail without body','emailEmpty')}</div></div>`,
    f=>{openCompanyGmail(f.to,f.subject,f.body);notify('Gmail compose requested. Check the company account; no email sent by CRM.');},'Open in Gmail',true);
  if(choose&&kinds.length>1)$('modalForm').elements.kind.onchange=async e=>{
    const form=$('modalForm'),old=message.kind;
    if(!confirm('Replace the current draft text with the selected template?')){e.target.value=old;return;}
    try{const next=await choose(e.target.value);if(form!==$('modalForm'))return;emailEditor({...next,to:form.elements.to.value},kinds,choose);}catch(err){notify(err.message);e.target.value=old;}
  };
}
async function emailJob(id,forced){
  const entry=db.jobs.find(e=>e.job.id===id);
  if(!entry||!['Approved','Sent','Confirmed'].includes(entry.status))throw Error('Approve the quote first.');
  const kinds=entry.status==='Confirmed'?[confirmedServices(entry)?'Booking confirmation':'Booking update','Quotation',...(confirmedServices(entry)?['Service voucher']:[])]:['Quotation','Follow-up'];
  const to=agentBy(entry.job.agentId)?.email||(/^\S+@\S+\.\S+$/.test(entry.job.contact||'')?entry.job.contact:'');
  async function choose(kind){
    if(!kinds.includes(kind))throw Error('This draft is not available.');
    const q=await request({action:kind==='Service voucher'?'voucher':'quote',id});
    return {...emailContent(q,kind),kind,to};
  }
  emailEditor(await choose(forced||kinds[0]),kinds,choose);
}
// Only consume a fully understood short request. Leave richer itineraries intact.
const paxTotal=j=>Number(j.adults)+Number(j.children)+Number(j.infants);
function paxCounts(f,plan=null){
  const count=(v,defaultValue)=>v===''||v==null?Number(defaultValue||0):Number(v);
  const text=f.text||'';
  const children=count(f.children,plan?.children??text.match(/\b(\d+)\s*(?:children|child|kids?|chd)\b/i)?.[1]);
  const infants=count(f.infants,plan?.infants??text.match(/\b(\d+)\s*(?:infants?|inf)\b/i)?.[1]);
  const explicit=text.match(/\b(\d+)\s*(?:pax|persons?|guests?)\b/i)?.[1];
  const adultText=text.match(/\b(\d+)\s*(?:adults?|adt)\b/i)?.[1];
  const total=count(f.pax,plan?paxTotal(plan):explicit??(adultText?Number(adultText)+children+infants:0));
  if(!total&&!f.pax&&!explicit&&!adultText&&!plan)return null;
  const adults=total-children-infants;
  if(![adults,children,infants].every(n=>Number.isInteger(n)&&n>=0&&n<=500)||adults<1)
    throw Error('Check Number of pax. Include children and infants and at least one adult. Max 500 per category.');
  return {adults,children,infants};
}
function pattayaShort(f){
  if(f.region!=='Thailand'||f.route?.trim()||
    f.scope==='Include hotels'||['Shared (SIC)','Mixed'].includes(f.airportMode)||
    (f.tourMode&&f.tourMode!=='As requested'))return null;
  let text=f.text.toLowerCase().replace(/[,;:*+\n•]/g,' ').replace(/\s+/g,' ').trim();
  function take(re){
    const m=text.match(re);
    if(m)text=text.replace(re,' ').replace(/\s+/g,' ');
    return m;
  }
  if(!take(/\bpattaya\b/))return null;
  const nights=Number(take(/\b(\d{1,3})\s*(?:n|nts|nights?)\b/)?.[1]);
  if(!nights||nights>365)return null;
  const pax=take(/\b(\d{1,3})\s*(?:pax|adults?|persons?)\b/);
  const coral=take(/\bcoral(?: island)?(?: tour)?(?: sic)?\b/);
  const show=take(/\balcazar(?: show)?(?: (vip|normal))?\b/);
  const garden=take(/\bno+ng\s*no+ch(?: garden| village)?(?: with show)?(?: (?:with )?tram(?: ride)?)?\b/);
  const skip=take(/\b(?:no|without) airport transfers?\b/);
  const code=take(/\b(bkk|dmk|bangkok airport)\b(?: airport)?/);
  text=text.replace(/\b(?:thailand|only|without hotel|land only|and|please|costing|quote|for)\b/g,' ');
  if(text.trim()||!(coral||show||garden)||nights<=Number(!!coral)+Number(!!garden))return null;
  if(!f.pax&&!pax)throw Error('Enter Number of pax or add 3 pax to the request.');
  const adults=f.pax?Number(f.pax)-Number(f.children||0)-Number(f.infants||0):Number(pax[1]);
  if(!adults||adults>500)throw Error('Check guest count (1–500).');
  const airport=code?.[1]==='dmk'?'DMK':'BKK',services=[];
  const rides=!skip&&f.airportMode!=='Not required';
  function add(day,name,category,basis,key){
    const date=offset(f.arrival,day-1);
    const options=db.rates.filter(r=>country(r.region)==='Thailand'&&r.city==='Pattaya'&&
      r.category===category&&r.basis===basis&&r.name.trim().toUpperCase().replace(/\s+/g,' ')===key&&
      (!date||((!r.start||r.start<=date)&&(!r.end||r.end>=date))));
    const valid=options.filter(r=>r.approved&&date&&r.start&&r.end);
    const pool=valid.length?valid:options;
    services.push({day,name,category,basis,rate:pool.length===1?pool[0]:null});
  }
  const ride=(day,label)=>add(day,label,'Airport','Vehicle',airport+' AIRPORT TO PATTAYA HOTEL');
  if(rides)ride(1,airport+' Airport → Pattaya hotel');
  function visit(day,label,key){
    add(day,label,'Activity','Person',key);
    add(day,label+' · private pickup and drop','Transfer','Unit',key+' · PRIVATE PICKUP AND DROP');
  }
  if(show){
    const tier=show[1]==='vip'?'VIP':'Normal';
    visit(1,'Alcazar Show · '+tier,'ALCAZAR '+tier.toUpperCase()+' PATTAYA');
  }
  if(coral)add(2,'Coral Island · SIC','Activity','Person','CORAL SIC');
  if(garden){
    const tram=garden[0].includes('tram');
    visit(coral?3:2,'Nong Nooch · show & Indian lunch'+(tram?' + tram':''),
      'NONG NOOCH GARDEN WITH SHOW WITH INDIAN LUNCH '+(tram?'+ TRAM RIDE':'PATTAYA'));
  }
  if(rides)ride(nights+1,'Pattaya hotel → '+airport+' Airport');
  return {adults,nights,services,rides,airport};
}
function openPattaya(p,f){
  closeModal();start(1,false);attachContact(agentBy(f.agentId));
  Object.assign(draft,detailsFrom(f),{region:'Thailand',base:'THB',adults:p.adults,children:+f.children||0,infants:+f.infants||0,nights:p.nights,
    stops:[{city:'Pattaya',nights:p.nights}],scope:scopes[1],airportMode:p.rides?transferModes[1]:transferModes[4],
    terms:'Hotels and flights excluded.',notes:'Quick estimate. Confirm dates, flight times, show availability, activity inclusions and pickup capacity.'+
      (p.rides?' Both '+p.airport+' rides use the airport pickup tariff.':' No airport transfers.')});
  draft.lines=p.services.map(({rate,day,name,category,basis})=>rate?fromRate(rate,day,name):
    {...blankLine(day),name,category,basis,city:'Pattaya'});
  dirty=true;editor();
}
function pastePlan(f){
  const stops=f.route.split(/[,;\n→]+/).filter(s=>s.trim()).map(s=>{
    const m=s.trim().match(/^(.+?)\s+(\d{1,3})\s*(?:n|nights?)?$/i);
    if(!m||!+m[2]||m[1].length>60)throw Error('Use City 2N, City 3N for the route.');
    return {city:m[1],nights:Number(m[2])};
  });
  let day=1;
  const services=[];
  for(const raw of f.text.split(/\n|;/)){
    const m=raw.trim().match(/^(?:day|d)\s*(\d+)\s*[-.:–]?\s*/i);
    if(m)day=Number(m[1]);
    const name=raw.trim().slice(m?.[0].length||0).trim();
    if(name)services.push({day,name});
  }
  return {region:f.region,stops,services,adults:+f.adults,children:+f.children,infants:+f.infants};
}
function transferWarning(lines){
  const counts=new Map();
  for(const l of lines){
    if(['Airport','Inter-hotel','Transfer'].includes(l.category)||/airport|intercity|inter.hotel|transfer|pick.up|pickup|drop.off/i.test(l.name)){
      counts.set(l.day,(counts.get(l.day)||0)+1);
    }
  }
  const days=[...counts].filter(([,n])=>n>1).map(([d])=>d);
  return days.length?banner('Check transfers on day '+days.join(', ')+'. Count a direct airport–hotel ride once. Keep separate rides for flight drop and pickup.'):'';
}
// Route-only Bali requests use the existing land package services and actual checkout days.
// Any additional request (including a full itinerary) continues through the AI planner.
function baliShort(f,counts){
  if(f.region!=='Bali'||!counts||f.scope==='Include hotels'||
      [f.airportMode,f.hotelMode,f.tourMode].some(v=>['Shared (SIC)','Mixed'].includes(v))||
      f.tourMode==='Not required'||f.hotelMode==='Not required')return null;
  let text=(f.text||'').toLowerCase().replace(/\b\d+\s*(?:pax|adults?|adt|children|child|kids?|infants?)\b/g,' ')
    .replace(/\b(?:bali|land only|without hotels?|no hotels?|please|costing|quote|package|chahiye|ka|ki|do)\b/g,' ');
  const stops=[];
  const route=/(\d{1,3})\s*(?:nights?|nts?|raat|n)?\s*(?:in\s+)?(kuta|ubud)\b|\b(kuta|ubud)\s*(\d{1,3})\s*(?:nights?|nts?|raat|n)?\b/g;
  text=text.replace(route,(_,a,b,c,d)=>{
    const city=b||c;stops.push({city:city[0].toUpperCase()+city.slice(1),nights:Number(a||d)});return ' ';
  });
  if(text.replace(/\b(?:and|aur|me|mein)\b|[\s,+&/→-]/g,'')||!stops.length||stops.length>2||
      stops.some(s=>!s.nights)||new Set(stops.map(s=>s.city)).size!==stops.length||
      stops.reduce((n,s)=>n+s.nights,0)>365)return null;
  const nights=stops.reduce((n,s)=>n+s.nights,0),services=[];
  const add=(day,slot,name)=>services.push({day,slot,name});
  if(f.airportMode!=='Not required')add(1,stops[0].city.toLowerCase(),'DPS airport → '+stops[0].city+' hotel · Private arrival');
  let day=1,ubudTour=false;
  function tour(d,group){
    for(const [,slot,label] of templates[0].filter(x=>x[0]===group&&x[1]!=='move'))add(d,slot,label);
  }
  for(const [i,stop] of stops.entries()){
    if(i){
      tour(day,4);ubudTour=true;
      add(day,'move',stops[i-1].city+' hotel → '+stop.city+' hotel · Inter-hotel transfer');
    }
    const free=Array.from({length:Math.max(0,stop.nights-1)},(_,n)=>day+n+1);
    if(stop.city==='Kuta'){
      if(free.length)tour(free.shift(),2);
      if(free.length)tour(free.shift(),3);
    }else if(free.length&&!ubudTour&&i===stops.length-1){tour(free.shift(),4);ubudTour=true;}
    day+=stop.nights;
  }
  if(f.airportMode!=='Not required')add(nights+1,stops.at(-1).city.toLowerCase(),stops.at(-1).city+' hotel → DPS airport · Departure');
  if(!services.length)return null;
  return {region:'Bali',stops,...counts,services,nights,suggested:true};
}
// A bare route means a complete suggested land package, not just transfers.
// Explicit tours, hotels, modes or custom text still use the regular AI flow.
function landShort(f,counts){
  const bali=baliShort(f,counts);if(bali)return bali;
  if(!counts||f.scope==='Include hotels'||[f.airportMode,f.hotelMode,f.tourMode].some(v=>v&&v!=='As requested'))return null;
  const cities={Thailand:['Bangkok','Pattaya','Phuket','Krabi'],Vietnam:['Da Nang','Hanoi']};
  const allowed=cities[f.region];if(!allowed)return null;
  const patterns=allowed.map(c=>c==='Da Nang'?'da\\s*nang':c.toLowerCase()).join('|');
  let text=(f.text||'').toLowerCase().replace(/\b\d+\s*(?:pax|adults?|adt|children|child|kids?|chd|infants?|inf|persons?|guests?)\b/g,' ')
    .replace(/\b(?:thailand|vietnam|land only|without hotels?|no hotels?|please|costing|quote|package|chahiye|ka|ki|do)\b/g,' ');
  const stops=[];
  // Consume one stop at a time so the count after a city is never stolen from
  // the following city in commands such as "2 Krabi 3 Phuket".
  const route=new RegExp('^(?:('+patterns+')\\s*(\\d{1,3})\\s*(?:nights?|nts?|raat|n)?\\b|(\\d{1,3})\\s*(?:nights?|nts?|raat|n)?\\s*(?:in\\s+)?('+patterns+')\\b)','i');
  const separators=/^(?:[\s,+&/→-]+|\b(?:and|aur|me|mein)\b)+/;
  while((text=text.replace(separators,'').trim())){
    const m=text.match(route);if(!m)return null;
    const city=allowed.find(c=>c.toLowerCase().replace(/\s/g,'')===(m[1]||m[4]).replace(/\s/g,''));
    stops.push({city,nights:Number(m[2]||m[3])});text=text.slice(m[0].length);
  }
  const nights=stops.reduce((sum,s)=>sum+s.nights,0);
  if(!nights||nights>365||stops.length>12||stops.some(s=>!s.nights)||stops.some((s,i)=>i&&s.city===stops[i-1].city))return null;
  const plan={region:f.region,stops,...counts,nights,services:[],suggested:true};
  const add=(day,name)=>plan.services.push({day,name});
  const airport=(day,city,drop=false)=>{
    const hub=({Phuket:'Phuket',Krabi:'Krabi',Pattaya:'Bangkok',Bangkok:'Bangkok'})[city]||city;
    add(day,drop?city+' hotel to '+hub+' airport departure PVT':hub+' airport to '+city+' hotel arrival PVT');
  };
  const south=c=>['Phuket','Krabi'].includes(c);
  const tours={
    Phuket:['Phi Phi Island tour by speedboat with lunch SIC (NPF optional)','Phuket City Tour + Tiger Kingdom (Medium Tiger) PVT','Carnival Magic with dinner PVT','James Bond Island tour speedboat SIC'],
    Krabi:['Four Islands tour by speedboat with lunch SIC (NPF optional)','Hot Spring & Emerald Pool with lunch PVT (NPF optional)','Seven Islands longtail with dinner SIC (NPF optional)'],
    Pattaya:['Coral Island SIC','Nong Nooch Garden with show and Indian lunch PVT','Alcazar Show normal PVT'],
    Bangkok:['Safari World with Marine Park and lunch PVT','Dinner cruise PVT'],
    'Da Nang':['Ba Na Hills cable car with buffet lunch SIC'],
    Hanoi:['Ha Long Bay day cruise with lunch SIC','Ninh Binh full-day tour SIC']
  };
  // Choose known, full-day SIC products from the actual Vietnam catalogue.
  // The name is the supplier's exact name, not a fabricated package or price.
  function vietnamTour(city,day,patterns){
    const date=offset(f.arrival,day-1);
    const rows=db.rates.filter(r=>r.region==='Vietnam'&&r.city===city&&r.category==='Activity'&&r.source?.startsWith('6.SIC TOURS')&&(!date||(!r.start||r.start<=date)&&(!r.end||r.end>=date)));
    return patterns.map(re=>rows.find(r=>re.test(r.name)&&!plan.services.some(x=>x.name===r.name))?.name).find(Boolean);
  }
  let day=1;
  airport(1,stops[0].city);
  for(const [i,stop] of stops.entries()){
    if(i){
      const last=stops[i-1].city;
      if(f.region==='Vietnam'||south(last)!==south(stop.city)){
        airport(day,last,true);airport(day,stop.city);
        // Flights are arranged separately, not included in the land costs.
      }else add(day,last+' hotel to '+stop.city+' hotel inter-hotel transfer PVT');
    }
    for(let j=1;j<stop.nights&&plan.services.length<95;j++){
      let options=tours[stop.city].slice(j-1);
      if(f.region==='Vietnam'){
        const patterns=stop.city==='Da Nang'?(j===1?[/ba\s*na.*lunch/i,/ba\s*na/i]:[/marble.*hoi\s*an/i,/hoi\s*an/i]):(j===1?[/ha\s*long.*(?:day|lunch)/i,/ha\s*long/i]:[/ninh\s*binh/i,/hoa\s*lu/i,/city tour/i]);
        const name=vietnamTour(stop.city,day+j,patterns);
        options=name?[name]:options;
      }
      const unused=options.filter(name=>!plan.services.some(x=>x.name===name));
      // Prefer a complete catalogue match; don't invent prices for absent rows.
      const name=unused.find(name=>pricingServices({...plan,services:[{day:day+j,name}]},f).every(x=>automaticRate(plan,x,f.arrival)))||unused[0];
      if(name)add(day+j,name);
    }
    day+=stop.nights;
  }
  airport(nights+1,stops.at(-1).city,true);
  return plan;
}
function preferShortPlan(ai,local,values){
  if(!local)return false;
  if(!ai||!Array.isArray(ai.stops)||!Array.isArray(ai.services))return true;
  const signature=p=>p.stops.map(s=>s.city.toLowerCase().replace(/\s/g,'')+':'+s.nights).join('|');
  if(signature(ai)!==signature(local))return true;
  const expected=pricingServices(local,values).filter(x=>['Airport','Inter-hotel'].includes(x.category||serviceCategory(x.name)));
  const actual=pricingServices(ai,values);
  if(actual.some(x=>['Hotel','Flight'].includes(x.category)||/^(?:suggested: )?(?:flight fare|domestic flight ticket|hotel accommodation)/i.test(x.name)))return true;
  const count=(rows,day,category)=>rows.filter(x=>x.day===day&&(x.category||serviceCategory(x.name))===category).length;
  if(expected.some(x=>count(actual,x.day,x.category||serviceCategory(x.name))!==count(expected,x.day,x.category||serviceCategory(x.name))))return true;
  if(ai.referenceInfo?.approvedRules)return false;
  const sightseeing=p=>new Set(pricingServices(p,values).filter(x=>{
    const r=automaticRate(p,x,values.arrival);return r&&['Activity','Disposal'].includes(r.category);
  }).map(x=>x.day)).size;
  const missing=p=>missingAutomaticRates(p,values).length;
  // Do not accept a transfer-only or partly unpriced model proposal when
  // the catalogue can construct a more complete itinerary for the same stay.
  if(!missing(local)){
    const transfers=p=>pricingServices(p,values).filter(x=>['Airport','Inter-hotel'].includes(automaticRate(p,x,values.arrival)?.category)).length;
    return !!missing(ai)||sightseeing(ai)<sightseeing(local)||transfers(ai)<transfers(local);
  }
  return sightseeing(ai)<sightseeing(local)&&missing(local)<=missing(ai);
}
const cleanService=s=>String(s||'').toLowerCase().replace(/^suggested\s*:\s*/,'').replace(/[^\p{L}\d]+/gu,' ').trim();
function serviceCategory(name){
  const n=cleanService(name);
  if(/\b(?:inter hotel|intercity|hotel to hotel|hotel transfer)\b/.test(n)&&!/airport/.test(n))return 'Inter-hotel';
  if(/\bairport\b/.test(n)&&/\b(?:pickup|pick up|drop|arrival|departure|transfer|hotel|to|from)\b/.test(n))return 'Airport';
  if(/\b(?:disposal|full day car|full day vehicle|private full day car|private full day vehicle)\b/.test(n))return 'Disposal';
  if(/\b(?:pickup|pick up|drop|return transfer|transport|transfer)\b/.test(n))return 'Transfer';
  if(/\b(?:guide)\b/.test(n))return 'Guide';
  return '';
}
// Established tariff aliases; only apply to unambiguous service names.
function baliSlot(x){
  if(x.slot)return x.slot;
  const n=cleanService(x.name),cat=serviceCategory(x.name);
  if(cat==='Airport'){
    if(/\b(?:kuta|tuban|legian|seminyak|kerobokan)\b/.test(n)&&!/\b(?:ubud|uluwatu|tanah lot|nusa dua|jimbaran|sanur|canggu|denpasar)\b/.test(n))return 'kuta';
    if(/\b(?:nusa dua|jimbaran|sanur|canggu|denpasar)\b/.test(n)&&!/\b(?:kuta|tuban|legian|seminyak|kerobokan|ubud|uluwatu|tanah lot)\b/.test(n))return 'south-airport';
    if(/\b(?:ubud|uluwatu|tanah lot)\b/.test(n)&&!/\b(?:kuta|tuban|legian|seminyak|kerobokan|nusa dua|jimbaran|sanur|canggu|denpasar)\b/.test(n))return 'ubud';
  }
  if(cat==='Disposal'&&!/half day|lempuyang|besakih|git git|candidasa|night|sunrise|lovina/.test(n))return 'full';
  if(cat==='Inter-hotel')return 'move';
  if(cat)return '';
  if(/\b(?:banana boat)\b/.test(n)&&/\bjet\s*ski\b/.test(n)&&/\bflying fish\b/.test(n)&&!/parasail|turtle|snorkel|scuba/.test(n))return 'water';
  if(/\bke?cak\b/.test(n)&&/uluwatu/.test(n)&&!/melasti|temple (?:and|plus|with) (?:ke?cak|dance)/.test(n))return 'dance';
  if(/uluwatu temple/.test(n)&&!/dance|ke?cak/.test(n))return 'temple';
  if(/ulun\s*danu|ulundanu/.test(n)&&!/handara|tanah lot/.test(n))return 'lake';
  if(/handara gate/.test(n)&&!/ulun\s*danu|ulundanu|tanah lot/.test(n))return 'gate';
  if(/tanah lot/.test(n)&&!/ulun\s*danu|ulundanu|handara/.test(n))return 'tanah';
  if(/kintamani|mt batur|mount batur/.test(n)&&/view|viewpoint/.test(n)&&!/jeep|trek|hot spring|rice|swing/.test(n))return 'view';
  if(/tegalalang|tegallalang/.test(n)&&/rice|terrace/.test(n)&&!/swing/.test(n))return 'rice';
  if(/(?:the )?real bali swing/.test(n)&&!/aloha|pioneer|tandem/.test(n))return 'swing';
  return '';
}
// Thai itinerary phrases are mapped to the supplier catalogue, not guessed prices.
// Expand only known products; explicit inclusions that are not offered stay unpriced.
function thaiService(plan,x,values={}){
  if(x.thaiKey)return [x];
  const n=cleanService(x.name), route=dayRoute(plan,x.day).toLowerCase();
  const privateRide=/\b(?:pvt|private)\b/.test(n), shared=/\b(?:sic|shared)\b/.test(n);
  const transfer=/\b(?:transfer|transport|pick up|pickup|drop|vehicle)\b/.test(n);
  const ticket=/\b(?:tickets?|admission|entry|entrance)\b/.test(n);
  const ticketOnly=ticket&&!/\b(?:with|including) (?:tickets?|admission|entry|entrance)\b/.test(n);
  const bad=/\b(?:via|stopover|surcharge|night surcharge|extra stop)\b/.test(n);
  const item=(key,label,category='Activity',basis='Person')=>({ ...x,thaiKey:key,name:label,category,basis });
  const exact=db.rates.filter(r=>country(r.region)==='Thailand'&&cleanService(r.name)===n);
  if(exact.length===1&&!(exact[0].category==='Airport'))return [item(n,x.name,exact[0].category,exact[0].basis)];
  if(bad||[ /\balcazar\b/, /\bno+ng\s*no+ch\b/, /\bsafari world\b/, /\bdinner cruise\b/, /\bcoral island\b/ ].filter(re=>re.test(n)).length>1)return [x];
  if(serviceCategory(x.name)==='Airport'&&!shared&&!/\b(?:tiger|zoo|tour|sightseeing|lunch|dinner|stop|via)\b/.test(n)){
    const code=n.match(/\b(bkk|dmk)\b/)?.[1]||(/don mueang|don muang/.test(n)?'dmk':/suvarnabhumi|suv airport/.test(n)?'bkk':'');
    const assumed=!code&&/bangkok airport|airport.*(?:pattaya|bangkok)|(?:pattaya|bangkok).*airport/.test(n);
    const airport=code||(assumed?'bkk':'');
    const city=/\bpattaya\b/.test(n)&&route.includes('pattaya')?'pattaya':
      /\bbangkok\b/.test(n)&&route.includes('bangkok')?'bangkok':'';
    if(airport&&city&&!/\b(?:pickup|pick up|arrival)\b.*\b(?:drop|departure)\b|\b(?:drop|departure)\b.*\b(?:pickup|pick up|arrival)\b/.test(n)){
      const departure=/\b(?:drop|departure)\b/.test(n)||new RegExp(city+'(?: hotel)? to (?:bangkok |bkk |dmk |suvarnabhumi |don mueang )?airport').test(n);
      const key=city==='bangkok'&&departure&&airport==='dmk'?'bangkok hotel to dmk airport':airport+' airport to '+city+' hotel';
      return [item(key,x.name+(assumed?' · BKK assumed; confirm airport':''),'Airport','Vehicle')];
    }
  }
  if(serviceCategory(x.name)==='Inter-hotel'&&!shared&&!/\b(?:via|stop|tour|sightseeing|lunch|dinner)\b/.test(n)){
    const m=n.match(/\b(pattaya|bangkok)(?: hotel)? (?:to )?(pattaya|bangkok)\b/);
    if(m&&m[1]!==m[2]&&route.includes(m[1])&&route.includes(m[2]))
      return [item(m[1]+' hotel to '+m[2]+' hotel',x.name,'Inter-hotel','Vehicle')];
  }
  if(/\b(?:without transport|no transfers?|no transport|no pickup|own transport|self transfer)\b/.test(n))return [x];
  let key='',ride='',label='';
  if(route.includes('pattaya')&&/\balcazar\b/.test(n)&&!/\b(?:premium|deluxe|dinner|meal|combo|other show)\b/.test(n)){
    const tier=/\bvip\b/.test(n)?'vip':'normal';
    key='alcazar '+tier+' pattaya';ride=key+' private pickup and drop';label='Alcazar Show · '+(tier==='vip'?'VIP':'Normal seat');
  }else if(route.includes('pattaya')&&/\bno+ng\s*no+ch\b/.test(n)&&!/\b(?:no lunch|without lunch|no show|without show|elephant|dinosaur|cycling|buffet dinner|safari ride)\b/.test(n)){
    // "Nong Nooch Safari" is not a named supplier product. If the user
    // explicitly requests a safari, do not silently replace that inclusion.
    if(/\bsafari\b/.test(n)&&/no+ng\s*no+ch[^\n.;]{0,50}\bsafari\b/i.test(values.text||''))return [{...x,category:'Activity',basis:'Person'}];
    const tram=/\btram\b/.test(n)&&!/\b(?:no tram|without tram)\b/.test(n);
    key='nong nooch garden with show with indian lunch '+(tram?'tram ride':'pattaya');
    ride=key+' private pickup and drop';label='Nong Nooch Garden · show & Indian lunch'+(tram?' + tram':'')+(/\bsafari\b/.test(n)?' · supplier garden package (no safari ride priced)':'');
  }else if(route.includes('bangkok')&&/\bsafari world\b/.test(n)&&!/\b(?:without lunch|no lunch|without marine|no marine|safari park only|marine park only)\b/.test(n)){
    if(shared){if(ticket)return [x];return [item('safari world sic','Safari World · SIC supplier package')];}
    key='safari world with marine park and lunch bangkok';ride='bangkok to safari to bangkok hotel';label='Safari World · Marine Park & lunch';
  }else if(route.includes('bangkok')&&/\bdinner cruise\b/.test(n)&&!/\b(?:meridian|princess|white orchid|luxury|royal|opulence|unicorn|sunset)\b/.test(n)){
    if(shared){if(ticket)return [x];return [item('dinner cruise sic','Dinner cruise · SIC supplier package')];}
    key='dinner cruise bangkok';ride='bangkok hotel to dinner cruise to bangkok hotel';label='Dinner cruise';
  }else if(route.includes('pattaya')&&/\bcoral island\b/.test(n)&&shared&&!/\b(?:private|pvt|speedboat only|without lunch|no lunch|parasailing|jet ski|banana boat)\b/.test(n)){
    return [item('coral sic','Coral Island · SIC supplier package')];
  }
  if(!key||shared)return [x];
  const rideRow=item(ride,label+' · private pickup and drop','Transfer',route.includes('bangkok')&&ride.startsWith('bangkok')?'Vehicle':'Unit');
  const activity=item(key,label);
  if(transfer&&!ticket&&!/\b(?:with transfer|including transfer|with pickup|including pickup)\b/.test(n))return [rideRow];
  // Transport is charged separately for a PVT tour unless tickets-only or
  // sightseeing transport is excluded; an explicit separate ride is deduped later.
  return (privateRide||/\b(?:with transfer|including transfer|with pickup|including pickup)\b/.test(n)||values.tourMode==='Private (PVT)')&&!ticketOnly&&values.tourMode!=='Not required'?[activity,rideRow]:[activity];
}
// Voucher wording → explicit catalogue slots. A component without a verified
// tariff stays visible, instead of quietly disappearing from the quotation.
function phuketServices(plan,x){
  if(x.hktKey||x.hktUnmatched)return null;
  const n=cleanService(x.name),route=dayRoute(plan,x.day).toLowerCase(),city=route.split(' → ').at(-1);
  if(!/phuket|krabi|khao lak|koh samui/.test(route))return null;
  if(/bangkok airport|dmk airport|bkk airport|pattaya hotel|chiang mai airport|chiang rai airport/.test(n)&&!/phuket airport|krabi airport|\bhkt\b|\bkbv\b/.test(n))return null;
  const pvt=/\b(?:pvt|private)\b/.test(n),sic=/\b(?:sic|shared)\b/.test(n);
  const onlyRide=/\b(?:only transfer|transfer only|only transport|transport only|only vehicle|vehicle only)\b/.test(n)||/\b(?:private|pvt) (?:return )?(?:pickup|pick up|transfer|transport)\b/.test(n)&&!/with lunch|with dinner|ticket|tour|show|visit/.test(n);
  const noRide=/\b(?:no transfer|no transfers|no vehicle|no transport|only tickets|ticket only|own transport)\b/.test(n);
  const excluded=/\b(?:npf|nff|national park(?: fees?)?|park fees?)\s+(?:not included|excluded|by own)\b|\b(?:without|exclude)\s+(?:npf|nff|national park)\b/.test(n);
  const included=!excluded&&/\b(?:npf|nff|national park(?: fees?)?|park fees?)\s+(?:included|inclusive)\b|\b(?:with|including)\s+(?:npf|nff|national park)\b/.test(n);
  const feeText=excluded?' · NPF excluded':included?' · NPF included':' · NPF optional';
  const list=[];
  const add=(key,label,category='Activity',basis='Person')=>list.push({...x,hktKey:key,name:label,category,basis});
  const ride=(key,label,category='Transfer')=>add(key,label,category,'Vehicle');
  const missing=(label,category='Activity',basis='Person')=>list.push({...x,hktUnmatched:true,name:label,category,basis});
  const kata=/\b(?:kata|karon)\b/.test(n)&&!/karon viewpoint|kata beach sightseeing/.test(n);
  const special=/tub ?kak|klong muang|panwa|naiyang|nai yang|natai|kamala|rawai|mai khao/.test(n);
  const krabi=city==='krabi',phuket=city==='phuket';
  const airport=/\b(?:airport|hkt|kbv)\b/.test(n)&&/arrival|departure|drop|pickup|pick up|transfer|hotel|resort/.test(n);
  const isHkt=/phuket airport|\bhkt\b|airport phuket/.test(n),isKbv=/krabi airport|\bkbv\b|airport krabi/.test(n);
  const departure=/checkout|check out|drop|departure|(?:hotel|resort) to (?:[a-z]+ )?airport|(?:hotel|resort) to (?:hkt|kbv)\b/.test(n);
  const serviceCity=departure?route.split(' → ')[0]:city;
  const tiger=/\b(?:tiger kingdom|tiger park|tiger medium|tiger big|tiger smallest)\b/.test(n);
  const tigerTicket=()=>{
    const tier=familyTiger(plan)||/smallest/.test(n)?277:/medium/.test(n)?273:/\bbig\b/.test(n)?274:/\bsmall\b/.test(n)?272:0;
    if(tier)add('hkt-'+tier,(/tiger park/.test(n)?'Tiger Park':'Tiger Kingdom')+' · '+({277:'Smallest',273:'Medium',274:'Big',272:'Small'}[tier])+' tiger ticket');
    else missing('Tiger ticket · select tiger tier');
  };
  if(airport&&(isHkt||isKbv)&&!sic){
    const hktKrabi=isHkt&&(/krabi hotel|ao nang/.test(n)||(!/phuket hotel|patong|kata|karon/.test(n)&&krabi));
    const khao=isHkt&&/khao lak|khaolak/.test(n);
    let key=isKbv?(serviceCity==='krabi'&&!/khao lak|khaolak/.test(n)?'kbv':''):khao?'hkt-22':hktKrabi?(departure?'hkt-69':'hkt-18'):kata?'hkt-17':'hkt';
    if(special&&!/mai khao/.test(n))key='';
    if(isHkt&&/phuket hotel/.test(n)&&serviceCity==='krabi'&&!hktKrabi&&!khao)return [{...x,hktUnmatched:true,category:'Airport',basis:'Vehicle',name:'Confirm airport destination · '+x.name}];
    const extra=/\+|\benroute\b|\ben route\b/i.test(x.name)||/disposal|city tour|samet nangshe|james bond|tiger kingdom|tiger park|mai khao beach/.test(n);
    const cityEnroute=/city tour/.test(n)&&!departure&&!hktKrabi&&!kata&&(!special||/mai khao/.test(n))&&!/samet nangshe|james bond|hot spring|tiger/.test(n);
    const tigerEnroute=tiger&&!/tiger park/.test(n)&&!departure&&!hktKrabi&&!kata&&!special&&!/city tour|samet nangshe|james bond|hot spring/.test(n)&&!/(?:rock|dolphin)/.test(n);
    if(/\bfortuner\b/.test(n))key=({hkt:'hkt-16','hkt-18':'hkt-19'}[key]||key);
    if(cityEnroute)ride('hkt-21','Phuket airport to Patong · enroute city tour (4 hours)','Airport');
    else if(tigerEnroute){ride('hkt-20','Phuket airport to Patong · enroute Tiger Kingdom','Airport');tigerTicket();}
    else{
      if(key)ride(key,departure?'Private airport departure · '+(key==='kbv'?'Ao Nang':hktKrabi?'Krabi':khao?'Khao Lak':kata?'Kata/Karon':'Patong'):'Private airport arrival · '+(key==='kbv'?'Ao Nang':hktKrabi?'Krabi':khao?'Khao Lak':kata?'Kata/Karon':'Patong'),'Airport');
      else missing(x.name,'Airport','Vehicle');
      if(extra){
        const hours=n.match(/(?:disposal for|disposal) 0?(6|8|10|12) hours?/);
        if(hours&&!/tiger|city tour|james bond|samet nangshe/.test(n)&&!hktKrabi&&!khao&&!special){
          ride('hkt-'+({6:211,8:212,10:213,12:214}[hours[1]]),'Separate private Phuket disposal · '+hours[1]+' hours','Disposal');
        }else if(tiger&&!/city tour|samet nangshe|james bond|hot spring|dolphin|rock/.test(n)&&!special&&!hktKrabi&&!khao){
          ride(/tiger park/.test(n)?'hkt-282':'hkt-281','Enroute private tiger attraction transfer');
          tigerTicket();
        }else{
          missing('Additional enroute sightseeing or disposal · '+x.name,'Transfer','Vehicle');
          if(tiger)tigerTicket();
        }
      }
    }
    return list;
  }
  if((/enroute|en route/.test(n)||/phuket city tour/.test(n)&&/tiger|dolphin|rock/.test(n))&&sic)return [{...x,hktUnmatched:true,name:x.name+' · PVT only; confirm',category:'Transfer',basis:'Vehicle'}];
  const cross=/phuket|patong/.test(n)&&/krabi|ao nang/.test(n)&&/checkout|check out|intercity|inter hotel|hotel transfer|transfer|hotel to/.test(n)&&/phuket/.test(route)&&/krabi/.test(route);
  const khaoCross=/khao lak|khaolak/.test(n)&&/checkout|check out|intercity|inter hotel|transfer/.test(n);
  if((cross||khaoCross)&&!airport&&!sic){
    const enroute=/enroute|en route|\+/.test(x.name.toLowerCase());
    if(special||kata)return [ {...x,hktUnmatched:true,category:'Inter-hotel',basis:'Vehicle'} ];
    if(khaoCross){const key=/krabi/.test(route)?'hkt-93':/phuket/.test(route)?'hkt-50':'';
      if(key)ride(key,'Private hotel transfer · '+route+' (confirm direction/zone)','Inter-hotel');else missing(x.name,'Inter-hotel','Vehicle');
    }else if(enroute&&/hot spring/.test(n)&&route.startsWith('krabi')&&!/emerald|emerlad|emerol/.test(n)){
      ride('hkt-77','Ao Nang to Phuket · enroute hot spring','Inter-hotel');
      if(/lunch/.test(n))add('hkt-110','Krabi lunch');
      if(included)add('hkt-npf-107','National park fees · Hot Spring & Emerald Pool');
      
      return list;
    }else{
      ride(/fortuner/.test(n)?'hkt-47':'cross','Private hotel transfer · '+route+' (Patong / Ao Nang)','Inter-hotel');
      if(enroute&&/hot spring/.test(n)&&/emerald|emerlad|emerol/.test(n)){
        ride('hkt-380','Enroute Hot Spring & Emerald Pool · private vehicle');
        if(!/without lunch|no lunch/.test(n))add('hkt-110','Krabi lunch');
        if(included)add('hkt-npf-107','National park fees · Hot Spring & Emerald Pool');
        return list;
      }
      if(enroute&&/city tour/.test(n)&&!/big buddha|hot spring/.test(n)){
        const extraStops=/dolphin|rock swing|rock beach/.test(n);
        ride(extraStops?'hkt-43':tiger?'hkt-41':'hkt-52','Enroute private city tour vehicle');
        if(tiger)tigerTicket();
        if(/dolphin/.test(n))add('hkt-'+(/\bvvip\b/.test(n)?315:/\bvip\b/.test(n)?314:/deluxe/.test(n)?313:312),'Dolphin Show ticket');
        if(/rock swing|rock beach/.test(n))add('hkt-302','Rock Beach Swing ticket');
        return list;
      }
      if(enroute&&tiger&&!/city tour|hot spring|dolphin|rock|james bond/.test(n)){
        ride(/tiger park/.test(n)?'hkt-282':'hkt-281','Enroute private tiger attraction transfer');
        tigerTicket();return list;
      }
    }
    if(enroute)missing('Enroute sightseeing · '+x.name,'Transfer','Vehicle');
    return list;
  }
  if(/ferry|by boat/.test(n)&&/checkout|check out|intercity|inter hotel|transfer/.test(n)&&/phuket/.test(route)&&/krabi/.test(route)&&sic){
    add(route.startsWith('krabi')?'hkt-151':'hkt-144','Shared ferry connection · '+route,'Transfer');
    if(pvt)missing('Private road portion · confirm supplement and ferry pickup/drop inclusions','Transfer','Vehicle');
    return list;
  }
  if(/\b(?:4|04|four|7|07|seven) islands?\b|phi phi|hong island|james bond/.test(n)&&!/airport|city tour|enroute|en route|samet nangshe/.test(n)){
    const four=/\b(?:4|04|four) islands?\b/.test(n),seven=/\b(?:7|07|seven) islands?\b/.test(n),phi=/phi phi/.test(n),hong=/hong island/.test(n),james=/james bond/.test(n);
    if(onlyRide&&pvt&&!sic){
      const key=krabi?(four?'hkt-74':seven?'hkt-75':'hkt-106'):phuket?(kata?'hkt-185':phi?'hkt-24':james?'hkt-25':''):'';
      if(key&&!special)ride(key,'Private return pier transfer · '+(krabi?'Ao Nang':kata?'Kata/Karon':'Patong'));else missing(x.name,'Transfer','Vehicle');
      return list;
    }
    if([four,seven,phi,hong,james].filter(Boolean).length!==1||/private boat|pvt boat|luxury boat|pvt long tail|private long tail|without lunch|no lunch|without dinner|no dinner/.test(n)||pvt&&!sic)return [{...x,hktUnmatched:true,category:'Activity',basis:'Person'}];
    const speed=/speed ?boat/.test(n),long=/long ?tail/.test(n);
    let key='',car='';
    if(krabi&&four&&(speed||long)){key=speed?'hkt-100':'four';car='hkt-74';}
    if(krabi&&seven&&(speed||long)){key=speed?'hkt-102':'hkt-101';car='hkt-75';}
    if(krabi&&hong&&(speed||long)){key=speed?'hkt-104':'hkt-103';car='hkt-106';}
    if(krabi&&phi&&speed&&!/bamboo|khai|catamaran/.test(n)){key='hkt-105';car='hkt-106';}
    if(phuket&&phi&&speed&&!/catamaran|maiton|big boat|private/.test(n)){key=/bamboo/.test(n)?'hkt-173':/khai/.test(n)?'hkt-172':'phi';car=kata?'hkt-185':'hkt-24';}
    if(phuket&&james&&!/catamaran|junk boat|private|without canoe|no canoe/.test(n)){key=speed?'hkt-162':long?'hkt-159':/big boat/.test(n)?'hkt-160':'';car=kata?'hkt-185':'hkt-25';}
    if(!key){
      missing(x.name);
      if(pvt&&sic&&!noRide&&krabi&&seven&&!special)ride('hkt-75','Private return pier transfer · Ao Nang');
      return list;
    }
    add(key,(four?'Four Islands':seven?'Seven Islands':phi?'Phi Phi Island':hong?'Hong Island':'James Bond Island')+' · '+(speed?'Speedboat':long?'Longtail':'Big boat')+(seven?' with dinner':hong?'':' with lunch')+(james?' & canoe':'')+' · SIC'+feeText);
    if(pvt&&!noRide){
      if(special||!car)missing('Private pier transfer · confirm hotel zone','Transfer','Vehicle');
      else ride(car,'Private return pier transfer · '+(krabi?'Ao Nang':kata?'Kata/Karon':'Patong'));
    }
    return list;
  }
  if(krabi&&/hot spring/.test(n)&&/emerald|emerlad|emerol/.test(n)&&!/enroute|en route/.test(n)){
    const cave=/tiger cave/.test(n),lunch=/lunch/.test(n);
    if(sic&&cave&&lunch&&!pvt){add(/tub ?kak/.test(n)?'hkt-108':'hkt-107','Hot Spring + Emerald Pool + Tiger Cave with lunch · SIC'+feeText);return list;}
    if(pvt&&!sic){
      ride('hkt-380','Hot Spring & Emerald Pool · private vehicle','Transfer');
      if(!/without lunch|no lunch/.test(n))add('hkt-110','Krabi lunch');
      if(included)add('hkt-npf-107','National park fees · Hot Spring & Emerald Pool');
      if(cave)missing('Tiger Cave additional stop · confirm inclusion');
      return list;
    }
  }
  if(phuket&&/melody/.test(n)&&/sunset/.test(n)&&sic&&!pvt){add('hkt-207','Melody sunset cruise · SIC (confirm dinner if required)');if(/dinner/.test(n))missing('Melody cruise dinner inclusion · confirm supplier');return list;}
  if(phuket&&/rafting|rafing/.test(n)&&/waterfall/.test(n)&&/flying ?fox/.test(n)&&/elephant/.test(n)&&/atv.*30/.test(n)&&sic&&!pvt){add('hkt-194','Rafting 5km + elephant trekking + waterfall + flying fox + ATV 30 min · SIC');return list;}
  if(!phuket)return null;
  const cityTour=/phuket city tour|phuket old town|kata beach sightseeing/.test(n),rock=/rock (?:beach )?swing/.test(n),dolphin=/dolphin/.test(n);
  if((cityTour||rock||dolphin||tiger)&&/elephant sanctuary|carnival magic|siam niramit|simon cabaret|fantasea|rafting|atv|zipline|aquarium|andamanda/.test(n))return [{...x,hktUnmatched:true,category:'Activity',basis:'Person'}];
  if((cityTour||rock||dolphin||tiger)&&!airport&&!/safari world|bangkok|krabi|enroute|en route/.test(n)&&!sic){
    if(!pvt&&!noRide&&!cityTour)return null;
    if(!noRide){
      if(special||kata)missing('Private sightseeing vehicle · confirm hotel zone','Disposal','Vehicle');
      else if(cityTour){
        const combo=tiger||rock||dolphin;
        const key=combo?(tiger&&!rock&&!dolphin?'hkt-41':'hkt-43'):/big buddha|big budha/.test(n)?'hkt-40':/half day/.test(n)?'hkt-39':'hkt-43';
        ride(key,combo?'Private Phuket sightseeing vehicle · '+(key==='hkt-41'?'6':'8')+' hours':'Private Phuket city tour vehicle · '+(key==='hkt-39'?'4':key==='hkt-40'?'5':'8')+' hours','Disposal');
      }else if(tiger&&dolphin&&!rock&&!/tiger park/.test(n))ride('hkt-42','Private Dolphin + Tiger Kingdom vehicle · 5 hours','Disposal');
      else if([tiger,rock,dolphin].filter(Boolean).length>1)ride('hkt-211','Private Phuket sightseeing vehicle · 6 hours','Disposal');
      else ride(tiger?(/tiger park/.test(n)?'hkt-282':'hkt-281'):rock?'hkt-303':'hkt-316','Private sightseeing pickup and drop');
    }
    if(onlyRide)return list;
    if(tiger)tigerTicket();
    if(rock)add('hkt-302','Rock Beach Swing ticket');
    if(dolphin)add('hkt-'+(/\bvvip\b/.test(n)?315:/\bvip\b/.test(n)?314:/deluxe/.test(n)?313:312),'Dolphin Show · '+(/\bvvip\b/.test(n)?'VVIP':/\bvip\b/.test(n)?'VIP':/deluxe/.test(n)?'Deluxe':'Regular')+' seat');
    if(/\blunch\b|\bdinner\b/.test(n))add('hkt-225','Phuket meal');
    return list;
  }
  if(/carnival magic|siam niramit|simon cabaret/.test(n)){
    if(/andaman|fantasea|gold seat|premium seat|royal seat|\bvip\b/.test(n))return [{...x,hktUnmatched:true,category:'Activity',basis:'Person'}];
    const dinner=/dinner/.test(n),carnival=/carnival magic/.test(n),siam=/siam niramit/.test(n);
    if(!pvt&&!sic&&!noRide)return null;
    if(carnival){add(dinner?(sic&&!noRide?'hkt-247':'hkt-246'):(sic&&!noRide?'hkt-245':'hkt-244'),'Carnival Magic · '+(dinner?'show & dinner':'show')+(sic&&!noRide?' · SIC transfer':''));
      if(pvt&&!noRide)ride('hkt-381','Carnival Magic · private return transfer');}
    else if(siam){add(dinner?(sic&&!noRide?'hkt-264':'hkt-263'):'hkt-262','Siam Niramit · Silver seat'+(dinner?' with dinner':'')+(sic&&dinner&&!noRide?' · SIC transfer':''));
      if(!noRide){if(pvt)ride(kata?'hkt-269':special?'hkt-270':'hkt-268','Siam Niramit · private return transfer');else if(sic&&!dinner)add('hkt-267','Siam Niramit · SIC return transfer','Transfer');}}
    else{add('hkt-217','Simon Cabaret · Regular seat');if(!noRide){if(pvt)ride(kata?'hkt-222':'hkt-221','Simon Cabaret · private return transfer');else if(sic)add(kata?'hkt-220':'hkt-219','Simon Cabaret · SIC return transfer','Transfer');}}
    return list;
  }
  if(/elephant sanctuary/.test(n)&&pvt){
    const key=/full day/.test(n)?'hkt-357':/half day/.test(n)?'hkt-356':/feed.*walk.*bath/.test(n)?'hkt-355':/feed.*walk/.test(n)?'hkt-354':/feed.*photo/.test(n)?'hkt-353':'';
    if(key)add(key,'Elephant sanctuary · '+(db.rates.find(r=>r.slot===key)?.name||'requested package'));else missing('Elephant sanctuary ticket · specify package (feed / walk / bath / half day)');
    if(!noRide)ride('hkt-358','Elephant sanctuary · private return transfer');
    return list;
  }
  return null;
}
function pricingServices(plan,values){
  plan={...plan,ages:values.ages||plan.ages||''};
  if(plan.region!=='Thailand')return plan.services;
  const groups=plan.services.map(x=>(phuketServices(plan,x)||thaiService(plan,x,values)).map(y=>({...y})));
  if(familyTiger(plan))for(const group of groups)for(const x of group){
    if(x.hktKey&&tigerTierSlots.has(x.hktKey)){x.hktKey='hkt-277';x.name=familyTigerLabel(x.name);}
    else if((x.category==='Activity'||!x.category)&&tigerTicketRate({category:'Activity',name:x.name})&&
      !/\b(?:transfer|pickup|pick up|drop|vehicle|disposal|city tour|dolphin|rock|enroute|airport|cave)\b/i.test(x.name)&&!x.hktKey){
      x.name=familyTigerLabel(x.name);x.category='Activity';x.basis='Person';
    }
  }
  const explicit=new Set(groups.filter(g=>g.length===1&&g[0].thaiKey).map(g=>g[0].day+'|'+g[0].thaiKey));
  const generated=new Set();
  return groups.flatMap(g=>g.filter(x=>{
    if(g.length===1||!x.thaiKey)return true;
    const k=x.day+'|'+x.thaiKey;
    if(explicit.has(k)||generated.has(k))return false;
    generated.add(k);return true;
  }));
}
// Match common CT-YK products only when the requested route and variant agree.
function phuketRate(plan,x){
  const n=cleanService(x.name),route=dayRoute(plan,x.day).toLowerCase();
  if(!/phuket|krabi/.test(route)||/surcharge|extra stop|via|enroute|en route|khao lak|khaolak|natai|tub kak|tubkak|klong muang|panwa|naiyang|ras(s)?ada|pier/.test(n))return '';
  const cat=serviceCategory(x.name);
  if(cat==='Airport'&&!/sic|shared|tour|tiger|lunch|dinner|disposal|samet nangshe|james bond|mai khao/.test(n)&&!/\+/.test(x.name)){
    const phuket=/phuket airport|hkt airport|airport hkt/.test(n);
    const krabi=/krabi airport|kbv airport|airport kbv/.test(n);
    if(phuket&&/krabi|ao nang/.test(n.replace(/phuket airport|hkt airport|airport hkt/g,'')))return /krabi.*(?:to|drop).*airport|departure/.test(n)?'hkt-69':'hkt-18';
    if(phuket&&route.includes('phuket'))return /karon|kata/.test(n)?'hkt-17':'hkt';
    if(krabi&&route.includes('krabi'))return 'kbv';
  }
  if(cat==='Inter-hotel'&&/phuket|patong/.test(n)&&/krabi/.test(n)&&route.includes('phuket')&&route.includes('krabi')&&!/sic|shared|tour|tiger|lunch|dinner|kata|karon/.test(n))return 'cross';
  if(cat==='Disposal'&&route.includes('phuket')){
    const hrs=n.match(/\b(6|8|10|12) (?:hours?|hrs?)\b/);
    if(hrs)return 'hkt-'+({6:211,8:212,10:213,12:214}[hrs[1]]);
  }
  if(cat&&cat!=='Other')return '';
  if(/\b(?:pvt|private)\b/.test(n)||/private boat|pvt boat|without lunch|no lunch|without dinner|no dinner|bamboo.*khai/.test(n))return '';
  if(route.includes('krabi')&&!route.includes('phuket')){
    if(/(?:4|four) (?:isl|islands?|island)/.test(n))return /speed ?boat/.test(n)?'hkt-100':/long ?tail/.test(n)?'four':'';
    if(/(?:7|seven) (?:isl|islands?|island)/.test(n))return /speed ?boat/.test(n)?'hkt-102':/long ?tail/.test(n)?'hkt-101':'';
    if(/hong island/.test(n))return /speed ?boat/.test(n)?'hkt-104':/long ?tail/.test(n)?'hkt-103':'';
    if(/phi phi/.test(n)&&/speed ?boat/.test(n)&&!/bamboo|khai|catamaran/.test(n))return 'hkt-105';
  }
  if(route.includes('phuket')&&/phi phi/.test(n)&&/speed ?boat/.test(n)&&!/catamaran|maiton|big boat/.test(n))return /bamboo/.test(n)?'hkt-173':/khai/.test(n)?'hkt-172':'phi';
  if(route.includes('phuket')&&/james bond/.test(n)&&/canoe/.test(n))return /speed ?boat/.test(n)?'hkt-162':/long ?tail/.test(n)?'hkt-159':/big boat/.test(n)?'hkt-160':'';
  return '';
}
function addPhuketParkFees(lines,text){
  for(const line of [...lines]){
    const r=getRate(line.rateId);
    if(!r?.source?.startsWith('CT-YK')||!/park fee excluded/i.test(r.name))continue;
    if(/(?:npf|nff|national park(?: fees?)?|park fees?)\s+(?:excluded|not included|by own)/i.test(line.label)||
       /\b(?:all|throughout)\s+(?:npf|nff|national park fees?)\s+(?:excluded|not included)\b/i.test(text||''))continue;
    if(!/\b(?:npf|nff|national park(?: fees?)?|park fees?)\s+(?:included|inclusive)\b|\b(?:with|including)\s+(?:npf|nff|national park)\b/i.test(line.label)&&!/\b(?:all|throughout)\s+(?:npf|nff|national park fees?)\s+included\b/i.test(text||''))continue;
    const fee=db.rates.find(t=>t.supplier===r.supplier&&t.source===r.source&&t.slot.startsWith('hkt-npf-'));
    if(fee&&!lines.some(l=>l.day===line.day&&l.rateId===fee.id))lines.push(fromRate(fee,line.day,'National park fee · '+line.label.replace(/ ·.*$/,'')));
  }
}
function automaticRate(plan,x,arrival){
  if(x.hktUnmatched)return null;
  if(x.hktKey){
    const candidates=db.rates.filter(r=>r.region==='Phuket & Krabi'&&r.source?.startsWith('CT-YK')&&r.slot===x.hktKey);
    const date=offset(arrival,x.day-1);
    const active=candidates.filter(r=>r.approved&&date&&r.start<=date&&r.end>=date);
    return active.length===1?active[0]:active.length>1?null:candidates.length===1?candidates[0]:null;
  }
  const region=plan.region,cat=serviceCategory(x.name),name=cleanService(x.name);
  if(cat==='Airport'&&/\b(?:pickup|pick up|arrival)\b/.test(name)&&/\b(?:drop|departure)\b/.test(name))return null;
  const regionRates=db.rates.filter(r=>country(r.region)===region);
  if(region==='Thailand'&&familyTiger(plan)&&/smallest/i.test(x.name)&&tigerTicketRate({category:'Activity',name:x.name})){
    const area=thaiRateArea(dayRoute(plan,x.day));
    const local=regionRates.filter(r=>smallestTigerRate(r)&&(r.region===area||r.region==='Thailand'&&thaiRateArea(r.city)===area));
    const date=offset(arrival,x.day-1),valid=local.filter(r=>(!r.start||date&&r.start<=date)&&(!r.end||date&&r.end>=date));
    return valid.length===1?valid[0]:null;
  }
  const slot=region==='Bali'?baliSlot(x):'';
  let candidates=[];
  if(region==='Thailand'&&!x.thaiKey&&['Airport','Inter-hotel'].includes(cat)){
    const normalized=thaiService(plan,x);
    if(normalized.length===1&&normalized[0].thaiKey)x=normalized[0];
  }
  if(x.thaiKey){
    candidates=regionRates.filter(r=>cleanService(r.name)===x.thaiKey&&r.category===x.category&&r.basis===x.basis);
  }else if(slot&&slot!=='move'&&!/\b(?:sic|shared)\b/.test(name)){
    candidates=regionRates.filter(r=>r.slot===slot||(slot==='south-airport'&&r.category==='Airport'&&r.basis==='Vehicle'&&/nusa dua/i.test(r.name)&&/sanur/i.test(r.name)));
  }else{
    // Exact normalized names plus a safe removal of generic "ticket" suffix.
    // Avoid choosing a different airport, tour tier or inclusion from vague token overlap.
    const normalize=s=>cleanService(s).replace(/\b(?:entry tickets?|entrance tickets?|tickets?|admission|entry fee)$/,'').replace(/\b(?:with|and)\b/g,' ').replace(/\s+/g,' ').trim();
    candidates=regionRates.filter(r=>(!cat||r.category===cat)&&normalize(r.name)===normalize(x.name));
    if(region==='Vietnam'&&candidates.length>1){const route=dayRoute(plan,x.day).toLowerCase();const local=candidates.filter(r=>r.city&&route.includes(r.city.toLowerCase()));if(local.length)candidates=local;}
  }
  if(!candidates.length&&region==='Thailand'&&!cat&&!x.thaiKey){
    const aliases=[
      [/^(?:coral island|coral island tour) (?:sic|shared)(?: tour)?$/,'coral sic'],
      [/^alcazar(?: show)? (?:standard|normal)(?: seat)?$/,'alcazar normal pattaya'],
      [/^alcazar(?: show)? vip(?: seat)?$/,'alcazar vip pattaya'],
      [/^nong nooch(?: garden)?(?: village)? with show (?:and|with) indian lunch$/,'nong nooch garden with show with indian lunch pattaya']
    ];
    const key=aliases.find(([pattern])=>pattern.test(name))?.[1];
    if(key)candidates=regionRates.filter(r=>r.category==='Activity'&&cleanService(r.name)===key);
  }
  if(region==='Thailand'&&cat==='Airport'&&!x.thaiKey){
    const route=dayRoute(plan,x.day).toLowerCase(),code=name.match(/\b(bkk|dmk)\b/)?.[1];
    if(code&&route.includes('pattaya')&&/\bpattaya\b/.test(name)&&!/tiger|zoo|via|stop|sic|shared|bangkok hotel/.test(name)){
      candidates=regionRates.filter(r=>r.category==='Airport'&&r.basis==='Vehicle'&&cleanService(r.name)===code+' airport to pattaya hotel');
    }else if(!candidates.length&&code&&route.includes('bangkok')&&/\bbangkok\b/.test(name)&&!/pattaya|tiger|zoo|via|stop|sic|shared/.test(name)){
      candidates=regionRates.filter(r=>r.category==='Airport'&&r.basis==='Vehicle'&&cleanService(r.name)===code+' airport to bangkok hotel');
    }
  }
  if(!candidates.length&&region==='Vietnam'){
    const normal=s=>cleanService(s).replace(/\bda nang\b/g,'danang').replace(/\bba na\b/g,'bana');
    const n=normal(x.name);
    const route=normal(dayRoute(plan,x.day));
    const inCity=r=>route.includes(normal(r.city));
    if(cat==='Airport'&&!/\b(?:via|stop|tour|lunch|dinner|sic|shared|surcharge|night|early|late|outside)\b/.test(n)){
      const named=regionRates.filter(r=>r.slot==='tsa-airport'&&inCity(r)&&normal(r.city)&&n.includes(normal(r.city)));
      candidates=named.length?named:regionRates.filter(r=>r.slot==='tsa-airport'&&inCity(r));
    }else if(/\b(?:transfer|transport|disposal|vehicle)\b/.test(n)&&!/sic|shared/.test(n)){
      if(/bana hills/.test(n)&&!/hoi an|hue|lunch|ticket/.test(n)){
        candidates=regionRates.filter(r=>r.source?.startsWith('3.ROAD')&&r.city==='Da Nang'&&normal(r.name)==='danang bana danang');
      }else if(/city tour/.test(n)&&/half day|full day/.test(n)&&!/lunch|dinner|airport|ticket|guide|sightseeing/.test(n)){
        const duration=n.includes('half day')?'half day':'full day';
        candidates=regionRates.filter(r=>r.source?.startsWith('3.ROAD')&&inCity(r)&&r.category==='Disposal'&&normal(r.name).includes(duration+' city tour')&&!/airport|dinner|lunch/.test(normal(r.name)));
      }
    }else if(/bana hills/.test(n)&&/cable car|golden bridge|ticket|admission/.test(n)&&!/sic|shared|fast track|vip|without cable|no cable/.test(n)){
      const meal=/\b(?:with|buffet) lunch\b/.test(n);
      candidates=regionRates.filter(r=>r.city==='Da Nang'&&r.source?.startsWith('5. SIGHTSEEING')&&
        /^bana hills cable car (?:with lunch combo )?golden bridge fantasy park$/.test(normal(r.name))&&/lunch/.test(normal(r.name))===meal);
    }else if(/bana hills/.test(n)&&/\b(?:sic|shared)\b/.test(n)){
      const meal=/\b(?:with|buffet) lunch\b/.test(n),noMeal=/\b(?:no meal|without lunch|no lunch)\b/.test(n);
      if(meal||noMeal)candidates=regionRates.filter(r=>r.city==='Da Nang'&&r.source?.startsWith('6.SIC TOURS')&&normal(r.name)===(meal?'sic full day bana hills with buffet lunch l':'sic full day bana hills no meal'));
    }
  }
  if(!candidates.length&&region==='Thailand'){
    const key=phuketRate(plan,x);
    if(key){
      const dedicated=/\bfortuner\b/.test(name)?({hkt:'hkt-16','hkt-18':'hkt-19',cross:'hkt-47'}[key]):'';
      candidates=regionRates.filter(r=>r.source?.startsWith('CT-YK')&&r.slot===(dedicated||key));
    }
  }
  const date=offset(arrival,x.day-1);
  const valid=candidates.filter(r=>r.approved&&date&&r.start<=date&&r.end>=date);
  if(valid.length===1)return valid[0];
  if(valid.length>1)return null;
  // Use a unique undated sheet rate; the server checks any explicit validity dates.
  return candidates.length===1?candidates[0]:null;
}
// Preview tariff matches without depending on a currently open costing draft.
function missingAutomaticRates(plan,values){
  return pricingServices(plan,values).filter(x=>!automaticRate(plan,x,values.arrival)&&
    !(plan.region==='Bali'&&serviceCategory(x.name)==='Inter-hotel'&&
      !/\b(?:separate|standalone|only transfer)\b/i.test(x.name)&&
      plan.services.some(y=>y.day===x.day&&serviceCategory(y.name)==='Disposal'&&automaticRate(plan,y,values.arrival))));
}
function automaticLines(plan,values){
  plan={...plan,ages:values.ages||plan.ages||''};
  const matched=pricingServices(plan,values).map(x=>({x,rate:automaticRate(plan,x,values.arrival)}));
  const lines=matched.map(({x,rate})=>{
    if(rate){const line=fromRate(rate,x.day,x.name.replace(/^Suggested:\s*/i,''));
      if(rate.source?.startsWith('CT-YK')&&rate.basis==='Vehicle'){
        const request=x.name+' '+(values.text||'');
        if(/\b(?:suv|fortuner)\b/i.test(request)&&paxTotal(plan)<=4&&rate.fleet.some(v=>v.name==='SUV'))line.vehicle='SUV';
        if(!x.hktKey&&(rate.slot==='hkt'||rate.slot==='kbv'||rate.slot==='cross'))line.label=(line.label+' · '+(rate.slot==='hkt'?'Patong':rate.slot==='kbv'?'Ao Nang':'Patong / Ao Nang')).slice(0,220);
      }
      if(line.category==='Inter-hotel'&&/\b(?:separate|standalone|only transfer)\b/i.test(x.name))line.separate=true;
      return line;}
    const category=x.category||serviceCategory(x.name)|| (x.slot==='move'?'Inter-hotel':x.slot==='full'?'Disposal':'Other');
    return {...blankLine(x.day),name:x.name.replace(/^Suggested:\s*/i,'').slice(0,300),category,
      basis:x.basis||(category==='Disposal'||category==='Airport'||category==='Inter-hotel'?'Vehicle':'Unit'),
      separate:category==='Inter-hotel'&&/\b(?:separate|standalone|only transfer)\b/i.test(x.name)};
  });
  if(plan.region==='Thailand')addPhuketParkFees(lines,values.text);
  if(plan.region==='Vietnam'){
    const suppliers=[...new Set(matched.filter(m=>m.rate?.source?.startsWith('3.ROAD')&&m.rate.basis==='Vehicle').map(m=>m.rate.supplier))];
    for(const supplier of suppliers){
      const fees=db.rates.filter(r=>r.slot==='tsa-operations'&&r.supplier===supplier);
      if(fees.length===1){
        const days=1+plan.stops.reduce((n,s)=>n+s.nights,0);
        const existing=lines.filter(l=>l.rateId===fees[0].id);
        if(!existing.length)lines.push({...fromRate(fees[0],1,'Operations fee and daily water · '+days+' days'),qty:days});
        else if(existing.length===1)existing[0].qty=days;
      }
    }
  }
  return lines;
}
function openAutomaticPlan(plan,values){
  const nights=validatePlan(plan);
  closeModal();start(1,false,false);attachContact(agentBy(values.agentId));
  Object.assign(draft,detailsFrom(values),{region:plan.region,stops:plan.stops,nights,base:currency(plan.region),
    adults:plan.adults,children:plan.children,infants:plan.infants});
  if(plan.suggested){draft.scope=scopes[1];draft.terms='Land only. Accommodation and flights excluded. Suggested sightseeing and leisure days; confirm inclusions and timings.';}
  draft.lines=automaticLines(plan,values);
  if(plan.referenceInfo){const h=plan.referenceInfo;draft.notes=[draft.notes,'AI itinerary references: '+h.savedVouchers+' saved vouchers, '+h.referenceItineraries+' reference itineraries; '+(h.approvedRules||0)+' approved rules supplied. Current supplier tariffs only; confirm unmatched services.'].filter(Boolean).join('\n');}
  if(plan.historyFallback)draft.notes+='\nUsed a catalogue-backed itinerary for the requested route because the AI suggestion was incomplete or had unmatched tariffs.';
  if(plan.unavailableFallback)draft.notes+='\nVoucher-based AI unavailable; local rate-based fallback.';
  dirty=true;editor();
  if(plan.referenceInfo)notify('AI consulted '+plan.referenceInfo.savedVouchers+' saved vouchers and '+plan.referenceInfo.referenceItineraries+' reference itineraries and '+(plan.referenceInfo.approvedRules||0)+' approved rules.');
}

function matchingRates(region,name){
  const tokens=s=>new Set(s.toLowerCase().match(/[\p{L}\d]{3,}/gu)?.filter(x=>!['and','the','with','from','for','suggested','pvt','sic','private','shared','tour','hotel'].includes(x))||[]);
  const words=tokens(name);
  return db.rates.filter(r=>country(r.region)===region).map(r=>{
    const keys=tokens(r.name+' '+r.city+' '+r.category);
    if(/airport/i.test(name)&&r.category!=='Airport')return {r,score:0};
    if(/intercity|inter.hotel/i.test(name)&&r.category==='Airport')return {r,score:0};
    const score=[...words].filter(w=>keys.has(w)).length;
    if(score===1&&tokens(r.city).has([...words].find(w=>keys.has(w))))return {r,score:0};
    return {r,score};
  }).filter(x=>x.score).sort((a,b)=>b.score-a.score).slice(0,6).map(x=>x.r);
}
const transferModes=['As requested','Private (PVT)','Shared (SIC)','Mixed','Not required'];
const scopes=['As requested','Land only · no hotel','Include hotels'];
const sources=['WhatsApp','Email','Call','PDF','Website','Other'];
const contacts=()=>db.agents||[];
let indexedAgents,agentIndex;
function agentBy(id){
  const agents=contacts();
  if(indexedAgents!==agents){indexedAgents=agents;agentIndex=new Map(agents.map(a=>[a.id,a]));}
  return agentIndex.get(id);
}
const agentName=a=>[a.agency,a.person].filter(Boolean).join(' · ');
function directory(mode='choose'){
  show('Agents & direct guests',`<div class="pair">${search('contactSearch','Agency, contact, phone, email or city') }
    ${btn('Add contact','agentAdd',mode,'primary','plus')}</div><div id="contactRows"></div>`,null,'',true);
  function refresh(){
    const query=$('contactSearch').value.toLowerCase().replace(/[\s()-]/g,'');
    const found=contacts().filter(a=>[a.agency,a.person,a.phone,a.email,a.city].join(' ').toLowerCase().replace(/[\s()-]/g,'').includes(query));
    $('contactRows').innerHTML=makeTable(['Agency / guest','Details','Queries',''],found.map(a=>{
      const count=db.jobs.filter(e=>e.job.agentId===a.id).length;
      return `<tr><td><b>${esc(a.agency)}</b><small>${esc([a.person,a.city].filter(Boolean).join(' · '))}</small></td>
        <td>${esc(a.phone)}<small>${esc(a.email)}</small></td><td>${count&&mode==='book'?btn('History · '+count,'agentHistory',a.id):count}</td>
        <td>${btn('Select','agentUse',a.id+'|'+mode,'primary')}${btn('Edit','agentEdit',a.id+'|'+mode)}</td></tr>`;
    }).join(''),'Add a contact once to reuse it across enquiries.');
  }
  $('contactSearch').oninput=refresh;refresh();
}
function contactForm(mode,a={}){
  show(a.id?'Edit contact':'New contact',`<div class="fields">
    ${select('Business','channel',a.channel||'B2B',['B2B','B2C'])}
    ${field('Agency or guest','agency',a.agency,'text','','Required','required maxlength="110"')}
    ${field('Contact person','person',a.person,'text','','','maxlength="90"')}
    ${field('City','city',a.city,'text','','','maxlength="80"')}
    ${field('Phone / WhatsApp','phone',a.phone,'tel','','Include country code','maxlength="40"')}
    ${field('Email','email',a.email,'email','','','maxlength="140"')}
    <small class="wide">Enter at least one phone or email. Details stay in the private directory. Previous quotes retain their original details.</small></div>`,
    async f=>{
      const res=await write({action:'saveAgent',agent:{...f,id:a.id||uid()}});
      if(mode==='book'){directory();return}
      useAgent(agentBy(res.focus),mode);
    },mode==='book'?'Save contact':'Save & continue');
}
function attachContact(a){
  if(!a)return;
  Object.assign(draft,{agentId:a.id,agent:a.agency,channel:a.channel,contact:a.phone||a.email});
}
function begin(mode='choose'){
  if(mode!=='switch')pendingRequest=null;
  if(contacts().length)directory(mode);else contactForm(mode);
}
let pendingRequest;
function useAgent(a,mode){
  if(mode==='switch'){
    const saved=pendingRequest;
    pendingRequest=null;
    intake(true,{...saved,agentId:a.id});return;
  }
  if(!a)throw Error('Reload the contact list.');
  if(mode==='attach'){
    closeModal();attachContact(a);dirty=true;editor();return;
  }
  if(mode.startsWith('template')){
    closeModal();start(Number(mode.slice(8)),true);attachContact(a);dirty=true;editor();return;
  }
  intake(mode!=='paste',{agentId:a.id,mode:mode==='manual'?'Manual Costing':mode==='paste'?'Paste Itinerary':'AI Costing',source:mode==='pdf'?'PDF':'WhatsApp'});
}
function requestFields(f){
  return select('Airport transfers','airportMode',f.airportMode,transferModes)+
    select('Hotel to hotel','hotelMode',f.hotelMode,transferModes)+
    select('Sightseeing transfers','tourMode',f.tourMode,transferModes)+
    select('Package','scope',f.scope||scopes[1],scopes);
}
function detailsFrom(f){
  return {...(f.existingId?{id:f.existingId}:{}),arrival:f.arrival||'',follow:f.follow||'',source:f.source||'',enquiry:f.text||'',ages:f.ages||'',
    airportMode:f.airportMode||'',hotelMode:f.hotelMode||'',tourMode:f.tourMode||'',scope:f.scope||''};
}
function intake(ai,f={}){
  const a=agentBy(f.agentId);
  const mode=f.mode||(ai?'AI Costing':'Paste Itinerary');
  show('New enquiry',`<div class="pair"><div><small>01 · CONTACT</small><strong>${esc(a?agentName(a):'Direct enquiry')}</strong>
    <small>${esc(a?[a.phone,a.email].filter(Boolean).join(' · '):'')}</small></div>${btn('Change','chooseAgent')}</div>
    <div class="rule"></div><h3>02 · Travel request</h3><div class="fields">
    ${select('Destination','region',f.region||'Thailand',countries)}
    ${select('Received via','source',f.source||'WhatsApp',sources)}
    ${field('Arrival','arrival',f.arrival,'date')+field('Follow-up','follow',f.follow,'date')}
    ${field('Number of pax','pax',f.pax??'','number','wide','Total guests, including children and infants')}
    ${field('Children','children',f.children??'','number','','Optional')+field('Infants','infants',f.infants??'','number','','Optional')}
    ${field('Child ages','ages',f.ages||'','text','wide','e.g. 5, 16 (comma separated)')}
    <small class="wide" id="paxHelp">Your total overrides the query. Leave blank to use the itinerary count.</small>
    ${requestFields(f)}
    <label class="wide">Import itinerary PDF<input id="queryFile" type="file" accept=".pdf,application/pdf"></label>
    <small class="wide" id="fileStatus">Text PDFs up to 4 MB · 30 pages. The original file is discarded. Paste text for scanned pages.</small>
    ${field('Enquiry / itinerary','text',f.text,'textarea','wide','2 Krabi 3 Phuket, 4 Kuta 2 Ubud, or paste a full itinerary…','maxlength="12000" rows="6"')}
    ${select('03 · Costing method','mode',mode,['AI Costing','Paste Itinerary','Manual Costing'],'wide')}
    <div class="wide fields" id="localPlan">
    ${field('Route in travel order','route',f.route,'text','wide','Bangkok 2N, Phuket 3N')}

    <small class="wide" id="localTip"></small></div>
    <p id="aiTip" class="wide hint">Check PDF text before sending. Remove names, contacts, IDs and rates. AI checks anonymized voucher itinerary patterns and available service names; current rates are matched inside CRM. Enter only cities and nights for a suggested land package (e.g. 2 Krabi 3 Phuket). Select pax above, or include pax in the request.</p></div>`,
    async values=>{
      const form=$('modalForm');
      if(form.dataset.pending)return;
      values.agentId=a?.id||'';values.existingId=f.existingId;
      if(values.text.length>12000)throw Error('Trim the itinerary to 12,000 characters.');
      const manual=values.mode==='Manual Costing',useAI=values.mode==='AI Costing';
      if(!manual&&!values.text.trim())throw Error('Paste a request or import a PDF.');
      const counts=paxCounts(values);
      if(counts){
        Object.assign(values,counts);
        values.pax=paxTotal(counts);
      }else if(!useAI)throw Error('Enter Number of pax or include it in the query.');
      if(!manual&&!useAI){
        const bali=baliShort(values,counts);
        if(bali){openAutomaticPlan(bali,values);return}
        const quick=pattayaShort(values);
        if(quick){openPattaya(quick,values);return}
      }
      if(manual){
        const stops=values.route.trim()?pastePlan({...values,text:''}).stops:[];
        const nights=stops.reduce((n,s)=>n+s.nights,0);
        if(stops.length>40||nights>365||['adults','children','infants'].some(k=>!Number.isInteger(+values[k])||+values[k]<(k==='adults'?1:0)||+values[k]>500))throw Error('Check nights and passenger counts.');
        closeModal();start(1,false);attachContact(a);
        Object.assign(draft,detailsFrom(values),{region:values.region,base:currency(values.region),stops,nights:nights||1,adults:+values.adults,children:+values.children,infants:+values.infants});
        dirty=true;editor();if(!stops.length)routeEditor();return;
      }
      form.dataset.pending='1';
      try{
        if(useAI)$('error').textContent='Checking voucher history and preparing itinerary…';
        const text=values.text+(counts?'\nConfirmed counts override request: '+counts.adults+' adults, '+counts.children+' children, '+counts.infants+' infants.':'')+'\nPreferences for this query only: Airport transfers '+values.airportMode+', hotel transfers '+values.hotelMode+', sightseeing transfers '+values.tourMode+', package '+values.scope+'. Respect explicit exclusions.';
        const plan=useAI?await request({text,region:values.region},null,'plan'):pastePlan(values);
        if(form!==$('modalForm')||!$('dialog').open)return;
        Object.assign(plan,counts||paxCounts(values,plan));
        if(useAI){
          // Preserve exact, fully understood Pattaya enquiries and their established tariff rules.
          const quick=pattayaShort(values);
          if(quick&&!plan.referenceInfo?.approvedRules){openPattaya(quick,values);const h=plan.referenceInfo;if(h){draft.notes+='\nAI consulted '+h.savedVouchers+' saved vouchers and '+h.referenceItineraries+' reference itineraries; exact requested tours kept.';notify('Voucher history checked; requested Pattaya services retained.');}return;}
          const local=landShort(values,counts||paxCounts(values,plan));
          if(preferShortPlan(plan,local,values)){
            openAutomaticPlan({...local,referenceInfo:plan.referenceInfo,historyFallback:true},values);
            notify('Voucher history checked. Used the catalogue-backed itinerary for the requested route.');return;
          }
          if(local)plan.suggested=true;
          openAutomaticPlan(plan,values);
        }else reviewPlan(plan,values,false);
      }catch(e){if(form===$('modalForm')&&$('dialog').open){
        if(useAI){const local=landShort(values,counts),quick=pattayaShort(values);
          if(local||quick){if(local)openAutomaticPlan({...local,unavailableFallback:true},values);else openPattaya(quick,values);notify('Voucher AI unavailable. Catalogue-based costing opened instead.');return;}}
        notify(e.message);}}
      finally{delete form.dataset.pending}
    },'Review services',true);
  const form=$('modalForm'),submit=form.querySelector('button[type=submit]');
  form.querySelector('[data-act=chooseAgent]').onclick=e=>{
    e.stopPropagation();
    if(form.dataset.pending)return;
    pendingRequest={...Object.fromEntries(new FormData(form)),existingId:f.existingId};begin('switch');
  };
  function toggle(){
    const m=form.elements.mode.value,ai=m==='AI Costing';
    $('localPlan').style.display=ai?'none':'grid';$('aiTip').hidden=!ai;
    $('localTip').textContent=m==='Manual Costing'?'Leave route blank for the city picker.':'Try “3 N Pattaya Coral Alcazar Noong Nooch 3 pax” with route blank. Other trips use route and one service per line.';
    submit.textContent=ai?'Generate costing':m==='Manual Costing'?'Open costing':'Calculate & review';
  }
  form.elements.mode.onchange=toggle;toggle();
  function previewPax(){
    const help=$('paxHelp');
    try{
      const v=Object.fromEntries(new FormData(form)),n=paxCounts(v);
      help.textContent=n?(v.pax?'Using box total':'From query')+' · '+paxTotal(n)+' pax · '+n.adults+' adults · '+n.children+' children · '+n.infants+' infants':'Enter total guests including children and infants, or include pax in the request.';
    }catch(err){help.textContent=err.message}
  }
  form.oninput=previewPax;previewPax();
  if(a)form.querySelector('.foot').insertAdjacentHTML('afterbegin',btn('Save enquiry only','leadOnly'));
  if(a)form.querySelector('[data-act=leadOnly]').onclick=async e=>{
    e.stopPropagation();
    if(form.dataset.pending||writer||!a||!form.reportValidity())return;
    const v=Object.fromEntries(new FormData(form));
    if(!v.text.trim()||v.text.length>12000)return notify('Enter the query in up to 12,000 characters.');
    try{
      const job={id:f.existingId||uid(),agentId:a.id,agent:a.agency,contact:a.phone||a.email,channel:a.channel,
        ...detailsFrom(v),region:v.region,base:currency(v.region),pendingDetails:true};
      const split=paxCounts(v);
      if(split)Object.assign(job,split,{paxKnown:true});
      await write({action:'save',job,status:'Enquiry'});
      home(0);notify('Enquiry saved. Open it to prepare costing.');
    }catch(err){notify(err.message)}
  };
  $('queryFile').onchange=async e=>{
    const file=e.target.files[0];if(!file)return;
    if(file.size>4000000)return notify('Choose a PDF up to 4 MB.');
    const area=form.elements.text;
    if(area.value.trim()&&!confirm('Replace the request text with PDF text?'))return;
    form.dataset.pending='1';submit.disabled=true;area.readOnly=true;e.target.disabled=true;
    $('fileStatus').textContent='Reading PDF…';
    try{
      const res=await fetch('/studio/crm/api',{method:'POST',headers:{'Content-Type':'application/pdf','X-WN-CRM':'1'},body:file});
      const data=await res.json();
      if(form!==$('modalForm'))return;
      if(!res.ok)throw Error(data.error||'PDF unavailable');
      area.value=data.text;form.elements.source.value='PDF';previewPax();
      $('fileStatus').textContent=data.pages+' pages · '+data.text.length+' characters. '+(data.empty.length?'No text on pages '+data.empty.join(', ')+'. ':'')+(data.text.length>12000?'Trim to 12,000 characters. ':'')+'Review before sending.';
      $('error').textContent='';
    }catch(err){if(form===$('modalForm'))$('fileStatus').textContent=err.message}
    finally{delete form.dataset.pending;submit.disabled=false;area.readOnly=false;e.target.disabled=false;e.target.value=''}
  };
}

let lastInput;
function validatePlan(plan){
  const nights=plan.stops.reduce((n,s)=>n+s.nights,0);
  if(!nights||nights>365||plan.stops.length>40||!plan.services.length||plan.services.length>100||
      plan.services.some(x=>x.name.length>200||x.day<1||x.day>nights+1)||
      ['adults','children','infants'].some(k=>!Number.isInteger(plan[k])||plan[k]<(k==='adults'?1:0)||plan[k]>500))
    throw Error('Check pax, route and service days. Use up to 100 services of 200 characters each.');
  return nights;
}
function reviewPlan(plan,values,ai){
  const nights=validatePlan(plan);
  plan={...plan,services:pricingServices(plan,values)};
  lastInput={ai,values};
  const choices=plan.services.map(x=>matchingRates(plan.region,x.name).filter(r=>!familyTiger({...plan,ages:values.ages||plan.ages})||!tigerTicketRate(r)||smallestTigerRate(r)));
  const preferred=plan.services.map(x=>automaticRate({...plan,ages:values.ages||plan.ages},x,values.arrival)?.id||'');
  preferred.forEach((id,i)=>{const r=db.rates.find(r=>r.id===id);if(r&&!choices[i].some(v=>v.id===id))choices[i].unshift(r);});
  show('Review itinerary',`<div class="pair"><b>${esc(routeText(plan))}</b>${btn('Edit request','backInput')}</div>
    <small>${esc([agentBy(values.agentId)?.agency,values.scope,values.airportMode&&'Airport · '+values.airportMode,values.hotelMode&&'Hotel · '+values.hotelMode,values.tourMode&&'Tours · '+values.tourMode].filter(Boolean).join(' / '))}</small>
    <p>${paxTotal(plan)} pax · ${plan.adults} adults · ${plan.children} children · ${plan.infants} infants</p>
    ${transferWarning(plan.services)}<details><summary>Original request</summary><p style="white-space:pre-wrap">${esc(values.text)}</p></details>
    <p class="hint">Check every day, transfer, inclusion and PVT/SIC basis. Recognized supplier rates are preselected. Expired or ambiguous rates require attention. Review all choices. Unmatched items stay unpriced. Edit guests, route and markup in the draft.</p>
    ${plan.services.map((x,i)=>`<div class="blocktop fields">
      <small class="wide">Day ${x.day} · ${esc(dayRoute(plan,x.day))} · proposed route</small>
      ${field('Day','day'+i,x.day,'number','','','required')}
      ${field('Service','name'+i,x.name,'text','','','required maxlength="200"')}
      <label class="wide">Supplier match<select name="rate${i}">
      <option value="">Rate required · choose later or enter manually</option>
      ${choices[i].map(r=>`<option value="${esc(r.id)}" ${preferred[i]===r.id?'selected':''}>${esc([tariffState(r),r.city,r.name,r.supplier,r.basis,r.fleet.length?'Vehicle options':fmt(r.rate,r.currency)].join(' · '))}</option>`).join('')}
      <option value="omit">Leave out of draft</option></select></label></div>`).join('')}`,
    f=>{
      const rows=[];
      plan.services.forEach((x,i)=>{
        const id=f['rate'+i],day=+f['day'+i],name=f['name'+i].trim();
        if(id==='omit')return;
        if(!name||!Number.isInteger(day)||day<1||day>nights+1)throw Error('Check service day and description.');
        const rate=choices[i].find(r=>r.id===id);
        rows.push({rate,day,name,category:plan.services[i].category,basis:plan.services[i].basis});
      });
      if(!rows.length)throw Error('Keep at least one service.');
      closeModal();
      start(1,false);
      attachContact(agentBy(values.agentId));
      Object.assign(draft,detailsFrom(values),{region:plan.region,stops:plan.stops,nights,base:currency(plan.region),
        adults:plan.adults,children:plan.children,infants:plan.infants});
      draft.lines=rows.map(({rate,day,name,category,basis})=>rate?fromRate(rate,day,name):
        {...blankLine(day),name,category:category||serviceCategory(name)||'Other',basis:basis||'Unit'});
      dirty=true;editor();
    },'Create editable draft',true);
}

// Corrections are explicitly authored and approved, not inferred from every edit.
function learning(){
  const rules=db.learningRules||[];
  const rows=rules.map(r=>`<tr><td><b>${esc(r.region)}</b><small>${r.enabled?'Active':'Inactive'}</small></td><td>${esc(r.instruction)}</td><td>${btn('Edit','learningEdit',r.id)}</td></tr>`).join('');
  show('AI memory',`<p class="hint">Teach reusable preferences, not guest details or rates. Active rules guide future AI itineraries for their destination. Pricing and capacity still come from the supplier catalogue.</p>${btn('Add correction','learningEdit','','primary','plus')}${makeTable(['Destination','Approved correction',''],rows,'No approved corrections yet.')}`,null,'',true);
}
function learningEdit(id='',region='All destinations'){
  const r=(db.learningRules||[]).find(x=>x.id===id)||{id:'',region,instruction:'',enabled:true};
  show('Teach AI',`<div class="fields">${select('Applies to','region',r.region,['All destinations',...countries],'wide')}
    ${field('Reusable correction','instruction',r.instruction,'textarea','wide','Example: For Kuta to Ubud, combine sightseeing and hotel transfer on the same disposal day.','maxlength="400" required rows="5"')}
    ${select('Status','status',r.enabled?'Active':'Inactive',['Active','Inactive'],'wide')}
    <p class="wide hint">Use only a general itinerary rule. Do not include guest or agent names, personal data, prices or credentials. Saving an active correction allows the AI to use its text on future requests. Existing bookings and supplier rates are unchanged.</p></div>`,
    async values=>{await write({action:'saveLearningRule',id:r.id,region:values.region,instruction:values.instruction,enabled:values.status==='Active'});if(draft){notify('AI correction saved. It applies to future AI requests.');}else learning();},'Save correction',true);
}
const commands={
  emailBlank:()=>emailEditor(),
  emailJob:id=>emailJob(id),emailQuote:id=>emailJob(id,'Quotation'),emailVoucher:id=>emailJob(id,'Service voucher'),
  emailCopy:async()=>{const el=$('modalForm').elements.body;try{await navigator.clipboard.writeText(el.value);notify('Message copied.')}catch{el.focus();el.select();notify('Message selected. Copy it manually.');}},
  emailEmpty:()=>{const f=$('modalForm').elements;openCompanyGmail(f.to.value,f.subject.value,'');notify('Gmail compose requested without body. Paste your copied message.');},
  learning,learningEdit:id=>learningEdit(id),teach:()=>learningEdit('',draft?country(draft.region):'All destinations'),
  menu:()=>document.body.classList.toggle('open'),
  retry:load,
  close:closeModal,
  view:i=>home(+i),
  stat:i=>home([0,0,1,2][i],i==='1'?'Follow-ups due':''),
  security:async()=>{
    const {events}=await request(null,null,'security');
    db.alerts=events.filter(e=>e.alert).length;
    nav();
    show('Security activity',banner('Latest 300 events since the service started. Alerts include blocked requests, repeated sign-in failures and backup errors. Times shown in India.')+
      makeTable(['Time · IST','Account','Activity','Status'],events.map(e=>`<tr><td>${esc(new Date(e.time).toLocaleString('en-IN',{timeZone:'Asia/Kolkata'}))}</td>
        <td>${esc(e.actor)}</td><td>${esc(e.action)}</td><td>${tag(e.alert?'Alert · '+e.status:String(e.status),e.alert?'warn':'ok')}</td></tr>`).join(''),'No activity recorded'),null,'',true);
  },
  reports,staffReport:()=>staffReport(),
  book:()=>{if(!dirty||confirm('Discard unsaved changes and open agents?')){if(draft){dirty=false;home(0)}directory('book')}},
  agentHistory:id=>{
    const a=agentBy(id);
    show(agentName(a),btn('New enquiry','agentUse',id+'|choose','primary','plus')+
      makeTable(['Ref','Route','Travel','Stage',''],db.jobs.filter(e=>e.job.agentId===id).map(e=>
       `<tr><td>${esc(e.job.reference)}</td><td>${esc(routeText(e.job))}</td><td>${dateStr(e.job.arrival)}</td><td>${statusTag(e.status)}</td>
       <td>${btn('Open','historyOpen',e.job.id)}${(e.job.pendingDetails?'':btn('Reuse trip','reuseTrip',e.job.id))}</td></tr>`).join('')),null,'',true);
  },
  historyOpen:id=>{closeModal();openJob(id)},
  reuseTrip:id=>{
    closeModal();openJob(id,true);attachContact(agentBy(draft.agentId));
    Object.assign(draft,{arrival:'',enquiry:'',notes:'',markup:'',tax:'',fx:{},source:''});
    draft.lines=draft.lines.map(l=>l.rateId?l:{...l,rate:'',child:'',infant:''});
    editor();notify('New draft. Check dates, guests, itinerary and rates.');
  },
  agentAdd:mode=>contactForm(mode),
  agentEdit:id=>{const [key,mode]=id.split('|');contactForm(mode,agentBy(key))},
  agentUse:id=>{const [key,mode]=id.split('|');useAgent(agentBy(key),mode)},
  chooseAgent:()=>begin(),
  attach:()=>begin('attach'),
  pdf:()=>begin('pdf'),
  ai:()=>begin('ai'),
  quick:()=>intake(false,{source:'WhatsApp'}),
  paste:()=>begin('paste'),
  manualStart:()=>begin('manual'),
  backInput:()=>intake(lastInput.ai,lastInput.values),
  match:i=>picker(draft.lines[i].day,+i),
  new:()=>begin(),
  route:routeEditor,
  stay:i=>{
    const s=stays(draft)[i];
    if(!draft.arrival)return notify('Select the arrival date first.');
    if(db.rates.some(r=>r.category==='Hotel'&&r.city?.toLowerCase()===s.city.toLowerCase()))
      picker(s.start,-1,s);
    else editLine({...blankLine(s.start),city:s.city,category:'Hotel',basis:'Room/night',nights:s.nights});
  },
  flight:()=>{
    const s=stays(draft);
    const day=s[1]?.start||1;
    editLine({...blankLine(day),category:'Flight',basis:'Person',name:s[1]?'Flight · '+dayRoute(draft,day):'Flight'});
  },
  start:i=>begin('template'+i),
  open:id=>openJob(id),
  duplicate:id=>{if(!dirty||confirm('Duplicate the last saved version and discard unsaved changes?'))openJob(id,true)},
  save:()=>save(),
  approve,
  booking,operations,followUp,voucher,tripQueue,
  queueStart:()=>{closeModal();begin()},
  sent:()=>stage('Sent'),
  closeCase:()=>{if(confirm('Close this record and keep it in history?'))return stage(jobEntry().status==='Confirmed'?'Cancelled':'Closed')},
  quote,
  print:()=>{
    $('paper').replaceChildren($('dialog').querySelector('.printpage').cloneNode(true));
    const old=document.title;
    document.title='CRM – '+draft.reference;
    window.print();
    document.title=old;
  },
  import:importRates,
  review:reviewRates,
  rateEdit:id=>editRate(structuredClone(getRate(id))),
  rateNew:()=>editRate({id:uid(),name:'',category:'Activity',basis:'Person',currency:'IDR',region:'Bali',city:'',supplier:'',
    rate:'',child:'',infant:'',note:'',source:'Manual',minimum:1,fleet:[]}),
  hotel:()=>editLine({...blankLine(),category:'Hotel',basis:'Room/night',nights:draft.nights}),
  service:day=>picker(+day),
  manual:day=>editLine(replaceIndex<0?blankLine(+day):{...blankLine(+day),name:draft.lines[replaceIndex].label||draft.lines[replaceIndex].name},replaceIndex),
  pick:id=>{
    const r=getRate(id),item=fromRate(r,cartDay);
    if(hotelStay&&r.category==='Hotel')item.nights=hotelStay.nights;
    editLine(item,replaceIndex);
  },
  editLine:i=>editLine(structuredClone(draft.lines[i]),+i),
  remove:i=>{if(confirm('Remove this service from the trip?')){draft.lines.splice(+i,1);linesChanged()}}
};
document.addEventListener('click',async ev=>{
  const t=ev.target.closest('[data-act]');
  if(!t||writer)return;
  if(!isAdmin()&&['import','review','rateEdit','rateNew','security','learning','learningEdit','teach','reports','staffReport'].includes(t.dataset.act)){notify('Administrator permission required.');return;}
  try{await commands[t.dataset.act](t.dataset.id)}catch(e){notify(e.message)}
});
$('dialog').addEventListener('cancel',e=>{if(writer)e.preventDefault();else lastInput=null});
$('admin').insertAdjacentHTML('afterbegin',icon('settings'));
$('logout').insertAdjacentHTML('afterbegin',icon('log-out'));
$('menu').innerHTML=icon('panel-left');
window.addEventListener('beforeunload',e=>{if(dirty||writer){e.preventDefault();e.returnValue=''}});
window.addEventListener('afterprint',()=>$('paper').replaceChildren());
window.addEventListener('pageshow',e=>{if(e.persisted)location.reload()});
load();
