"""CRM routes with server-side staff and administrator permissions."""
import asyncio
import sys
import subprocess
import studio_security as guard
import secrets
import json
import logging
from contextlib import asynccontextmanager
from functools import lru_cache
import time
from copy import deepcopy
from datetime import datetime, timezone, timedelta
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Request, BackgroundTasks
from fastapi.responses import JSONResponse, HTMLResponse, RedirectResponse, Response
from pydantic import ValidationError

from staff_report import account_actor, record_activity, report_range, build_report, export_report
from crm_store import Store, Conflict, TooLarge
from crm_learning import save_rule
from crm_pricing import Agent, Job, Rate, calculate, uid
from crm_rates import parse_rates, CURRENCY, REGIONS
from hotel_catalogue import HOTELS

ROOT = Path(__file__).resolve().parents[1]
FILES = ROOT / 'operations'
ZONE = timezone(timedelta(hours=5,minutes=30))
PRIVATE = {'Cache-Control':'private, no-store','X-Frame-Options':'DENY','X-Robots-Tag':'noindex, nofollow',
           'Referrer-Policy':'same-origin','X-Content-Type-Options':'nosniff'}
POLICY = ("default-src 'none'; connect-src 'self'; style-src 'unsafe-inline'; "
          "script-src 'nonce-NONCE'; img-src data: https://images.unsplash.com; "
          "form-action 'self'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
logger=logging.getLogger('uvicorn.error')


class Problem(Exception):
    pass


def reply(data, status=200):
    return JSONResponse(data,status_code=status,headers=PRIVATE)


def failure(message,status=400):
    return reply({'error':message},status)


@lru_cache(maxsize=1)
def page():
    source=(FILES/'crm.html').read_text(encoding='utf8')
    for name in ('crm.css','email-drafts.js','crm.js'):
        source=source.replace('/* '+name+' */',(FILES/name).read_text(encoding='utf8'))
    logo=(ROOT/'prototype/wandernest-logo.svg').read_text(encoding='utf8')
    return source.replace('<!-- logo -->',logo)


def quote_payload(entry):
    """Only these fields are permitted in the client-facing printout."""
    job=entry['job']
    return {**{k:job[k] for k in ('agent','reference','region','arrival','nights','adults','children',
                                   'infants','base','terms','expires')},
            'route':' → '.join(f"{stop['city']} {stop['nights']}N" for stop in job.get('stops',[])),
            'total':entry['result']['selling'],'approved':entry['approvedOn'],
            'days':[{'day':row['day'],'text':row['name']+(
                ' · '+line['occupancy']+' · '+str(line['qty'])+' room(s), '+str(line['nights'])+' night(s)'
                if row['category']=='Hotel' else '')}
                for line,row in zip(job['lines'],entry['result']['rows'])]}


def save_agent(state,body):
    agent=Agent.model_validate(body['agent'])
    agents=state.setdefault('agents',[])
    if not agent.phone and not agent.email:
        raise Problem('Add a phone number or email so this contact can be found again.')
    if agent.phone and sum(c.isdigit() for c in agent.phone)<6:
        raise Problem('Check the phone number.')
    def identity(a):
        return (a['agency'].casefold(),a['person'].casefold(),a['channel'])
    row=agent.model_dump()
    for existing in agents:
        if existing['id']!=agent.id and identity(existing)==identity(row):
            raise Problem('This contact already exists. Select the saved contact or enter a different person.')
    agents[:]=[row]+[a for a in agents if a['id']!=agent.id]
    return agent.id


def read_pdf(data):
    process=subprocess.run([sys.executable,'-I',str(Path(__file__).with_name('crm_pdf.py'))],
        input=data,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,timeout=11,
        env={'LANG':'C.UTF-8'},check=True)
    return json.loads(process.stdout)


def save_case(state,body,now):
    job=Job.model_validate(body['job'])
    status=body['status']
    if status not in ('Enquiry','Costing','Approved'):
        raise Problem('Invalid stage.')
    if job.agentId and not any(a['id']==job.agentId for a in state.get('agents',[])):
        raise Problem('Refresh and select a saved contact.')
    if not job.agent:
        raise Problem('Enter the guest or agency name to save.')
    existing=next((x for x in state['jobs'] if x['job']['id']==job.id),None)
    if existing and existing['status'] not in ('Enquiry','Costing'):
        raise Problem('This quotation is locked. Duplicate it to revise.')
    job.reference=existing['job']['reference'] if existing else 'WN-'+job.id[:8].upper()
    result=calculate(job,state['rates'],now.date())
    if status=='Approved':
        if not result['ready'] or body.get('confirmed') is not True:
            raise Problem('Resolve the cost checks and confirm the quotation.')
        for line,row in zip(job.lines,result['rows']):
            if row['category']=='Hotel' and not line.occupancy:
                raise Problem('Add the room category and occupancy.')
    entry=dict(job=job.model_dump(),updated=now.isoformat(),result=result,status=status,
               approvedOn=now.date().isoformat() if status=='Approved' else '',paid='0',
               supplierStatus='Pending',bookingRef='',history=(existing or {}).get('history',[]))
    if not existing or existing['status']!=status:
        entry['history'].append([status,entry['updated']])
    if existing:
        entry['staffEvents']=existing.get('staffEvents',[])
        state['jobs'].remove(existing)
    state['jobs'].insert(0,entry)
    return job.id


def work_items(item):
    return item.get('operations') or [
        {'status':item.get('supplierStatus','Pending'),'ref':''}
        for row in item['result']['rows']]


def update_work(state,body,now):
    item=next((x for x in state['jobs'] if x['job']['id']==body.get('id')),None)
    if not item:
        raise Problem('Record missing.')
    if body['action']=='followUp':
        if item['status'] not in ('Approved','Sent'):
            raise Problem('Follow up on an open quotation.')
        when=str(body.get('follow',''))
        if when:
            try:
                if datetime.strptime(when,'%Y-%m-%d').date().isoformat()!=when:
                    raise ValueError()
            except ValueError:
                raise Problem('Invalid follow-up date.')
        note=str(body.get('note','')).strip()
        if len(note)>500 or not (note or when):
            raise Problem('Enter a follow-up date or a short note.')
        item['job']['follow']=when
        event='Follow-up'+(' · '+when if when else ' complete')+(' · '+note if note else '')
    else:
        if item['status']!='Confirmed':
            raise Problem('Confirm the booking first.')
        rows=body.get('operations')
        if not isinstance(rows,list) or not rows or len(rows)!=len(item['result']['rows']):
            raise Problem('Review every booked service.')
        ops=[]
        for row in rows:
            if not isinstance(row,dict) or row.get('status') not in ('Pending','Requested','Confirmed'):
                raise Problem('Invalid service status.')
            ref=str(row.get('ref','')).strip()
            if len(ref)>120:
                raise Problem('Shorten the service reference.')
            ops.append(dict(status=row['status'],ref=ref))
        statuses={x['status'] for x in ops}
        supplier=next(iter(statuses)) if len(statuses)==1 else 'Requested'
        actual=str(body.get('actual',''))
        if actual and (not actual.isascii() or len(actual)>18 or not actual.replace('.','',1).isdigit()
                       or len(actual.partition('.')[2])>2 or Decimal(actual)<Decimal(item.get('supplierPaid') or '0')):
            raise Problem('Enter a valid actual cost covering supplier payments.')
        if not actual and Decimal(item.get('supplierPaid') or '0')>Decimal(item['result']['subtotal']):
            raise Problem('Actual cost required for these payments.')
        item.update(operations=ops,supplierStatus=supplier,actual=actual)
        event='Operations · '+str(sum(x['status']=='Confirmed' for x in ops))+'/'+str(len(ops))+' confirmed'
    item['updated']=now.isoformat()
    item['history'].append([event,item['updated']])


def voucher_payload(item):
    if item['status']!='Confirmed' or not item.get('operations') or any(
            row['status']!='Confirmed' for row in item['operations']):
        raise Problem('Confirm every service before issuing a voucher.')
    q=quote_payload(item)
    return {k:q[k] for k in ('agent','reference','region','route','arrival','nights','adults','children','infants','days')}


def change_status(state,body,now):
    item=next((x for x in state['jobs'] if x['job']['id']==body['id']),None)
    if not item:
        raise Problem('Record missing. Reload your workspace.')
    stage=body['status']
    allowed={'Approved':['Sent','Confirmed','Closed'],'Sent':['Confirmed','Closed'],
             'Enquiry':['Closed'],'Costing':['Closed'],'Confirmed':['Confirmed','Cancelled']}
    if stage not in allowed.get(item['status'],[]):
        raise Problem('This change is not available.')
    until=item['job']['expires']
    if item['status'] in ('Approved','Sent') and stage in ('Sent','Confirmed') and (
            (until and until<now.date().isoformat()) or item['job']['arrival']<now.date().isoformat()):
        raise Problem('This offer has expired. Duplicate it to reprice.')
    if stage=='Confirmed':
        payment=str(body.get('paid','0'))
        if not payment.replace('.','',1).isdigit() or len(payment)>18 or len(payment.partition('.')[2])>2:
            raise Problem('Enter a valid amount paid.')
        if Decimal(payment)>Decimal(item['result']['selling']):
            raise Problem('Payment exceeds the trip total.')
        settled=str(body.get('supplierPaid',item.get('supplierPaid','')))
        if settled and (len(settled)>18 or not settled.isascii() or
                        not settled.replace('.','',1).isdigit() or len(settled.partition('.')[2])>2
                        or Decimal(settled)>Decimal(item.get('actual') or item['result']['subtotal'])):
            raise Problem('Supplier payments must be between zero and the recorded cost.')
        item['supplierPaid']=settled
        supplier=body.get('supplierStatus',item.get('supplierStatus','Pending'))
        if item.get('operations') and supplier!=item['supplierStatus']:
            raise Problem('Update supplier status in Operations.')
        if supplier not in ('Pending','Requested','Confirmed'):
            raise Problem('Invalid confirmation state.')
        item.update(paid=payment,supplierStatus=supplier,bookingRef=str(body.get('bookingRef',''))[:150])
    if stage=='Confirmed' and not item.get('operations'):
        item['operations']=work_items(item)
    item.update(status=stage,updated=now.isoformat())
    item['history'].append([stage,item['updated']])


def rate_fingerprint(rate):
    excluded=('id','approved') if rate.get('category')=='Hotel' else ('id','start','end','approved','bookingStart','bookingEnd','maxRooms','market')
    return json.dumps({k:v for k,v in rate.items() if k not in excluded},sort_keys=True)


def revise_rates(state,body,now):
    rates=state['rates']
    by_id={x['id']:x for x in rates}
    if body['action']=='approveRates':
        ids=set(body['ids'])
        if not ids or not ids.issubset(by_id) or not body.get('confirmed'):
            raise Problem('Select and verify supplier rates.')
        for identity in ids:
            r=by_id[identity]
            if r['category']=='Hotel' and r.get('source','').startswith('Hotel contract · '):
                raise Problem('Hotel contract dates are fixed. Import a revised contract instead.')
            if r['currency']!=body['currency']:
                raise Problem('Only approve one currency at a time.')
            checked=Rate.model_validate({**r,'start':body['start'],'end':body['end']})
            if not checked.start or checked.end<max(checked.start,now.date().isoformat()):
                raise Problem('Set a valid, confirmed date range.')
            if len(ids)>1 and 'Conflicting duplicate' in checked.note:
                raise Problem('Review conflicting duplicate rates individually.')
            r.update(start=checked.start,end=checked.end,approved=True)
        return
    incoming=body['rates']
    if not 1<=len(incoming)<=1200:
        raise Problem('Select 1–1,200 rates.')
    fingerprints = {rate_fingerprint(x) for x in rates}
    for raw in incoming:
        rate=Rate.model_validate(raw)
        if rate.category=='Hotel' and rate.basis!='Room/night':
            raise Problem('Select room/night pricing for hotels.')
        if not rate.name or not rate.supplier:
            raise Problem('Supplier and service name are required.')
        if (rate.basis=='Vehicle' and not rate.fleet) or (rate.basis!='Vehicle' and rate.rate==''):
            raise Problem('Enter the supplier price.')
        rate.approved=False
        if rate.category=='Hotel':
            if not rate.start or not rate.end or rate.start>rate.end:
                raise Problem('Hotel rates require confirmed stay dates.')
            if rate.source.startswith('Hotel contract · ') and (not rate.market or not rate.city
                    or bool(rate.bookingStart)!=bool(rate.bookingEnd)
                    or (rate.bookingEnd and rate.bookingStart>rate.bookingEnd)):
                raise Problem('Hotel contract requires city, market and valid booking dates.')
        else:
            rate.start=rate.end=''
        fingerprint=rate_fingerprint(rate.model_dump())
        if body['action']=='importRates' and fingerprint in fingerprints:
            continue
        fingerprints.add(fingerprint)
        old=by_id.get(rate.id)
        if old:
            if body['action']=='importRates':
                # An upload cannot overwrite a live tariff or reprice an approved quote.
                rate.id=uid()
            elif old['approved'] or old['category']=='Hotel':
                rate.id=uid()
            else:
                rates.remove(old)
        rates.insert(0,rate.model_dump())
        by_id[rate.id]=rates[0]


async def limited_body(request,maximum):
    raw=bytearray()
    async for part in request.stream():
        if len(raw)+len(part)>maximum:
            raise TooLarge()
        raw.extend(part)
    return bytes(raw)


def crm_router(valid, storage=Store, planner=None, managed=None):
    async def access(request):
        if valid(request,'admin'):
            request.state.crm_actor=['admin','Administrator']
            return 'admin'
        if valid(request,'staff'):
            request.state.crm_actor=['shared-staff','Shared staff login']
            return 'staff'
        user=await managed(request) if managed is not None else None
        if user:
            request.state.crm_actor=account_actor(user)
            return 'staff'
        return ''

    def workspace_data(state, revision, role):
        data={k:v for k,v in state.items() if k!='voucherBook' and (role=='admin' or k!='learningRules')}
        data['jobs']=[{k:v for k,v in j.items() if k!='staffEvents'} for j in state['jobs']]
        return {**data,'revision':revision,'accessRole':role}

    @asynccontextmanager
    async def lifecycle(_app):
        # Verify the actual deployed read/decrypt path, without delaying other tools.
        async def preflight():
            try:
                saved, revision = await load(True)
                page()
                for rate in saved['rates']:
                    Rate.model_validate(rate)
                logger.info('CRM private workspace verified')
                await storage().backup(saved,revision)
                from auth_store import StaffStore, PickupStore
                await StaffStore().backup()
                await PickupStore().backup()
            except Exception as exc:
                logger.error('CRM preflight unavailable (%s)',type(exc).__name__)

        task=asyncio.create_task(preflight())
        try:
            yield
        finally:
            if not task.done():
                task.cancel()
            await asyncio.gather(task,return_exceptions=True)

    router=APIRouter(prefix='/studio/crm',include_in_schema=False,lifespan=lifecycle)
    cache={}
    lock=asyncio.Lock()
    pdf_lock=asyncio.Lock()

    async def load(fresh=False):
        async with lock:
            if fresh or 'state' not in cache or time.monotonic()-cache['time']>90:
                state,rev=await storage().read()
                cache.update(state=state,revision=rev,time=time.monotonic())
            return cache['state'],cache['revision']

    if planner is not None:
        @router.post('/plan')
        async def plan(request: Request):
            return await planner(request, load)

    @router.head('')
    @router.get('')
    async def crm_home(request: Request):
        role=await access(request)
        if not role:
            return RedirectResponse('/studio/login?role=staff&target=crm',status_code=303)
        nonce=secrets.token_urlsafe(24)
        html=page().replace('<script>',f'<script nonce="{nonce}">',1)
        if role=='admin':
            html=html.replace('<div class="bottom">','<div class="bottom"><a href="/studio/crm/manager/orion">ORION · Operations</a><a href="/studio/crm/manager/ledger">LEDGER · Finance</a>',1)
        if role=='staff':
            html=html.replace('<div class="avatar">A</div> <strong>Admin</strong>','<div class="avatar">S</div> <strong>Staff</strong>').replace('href="/studio/admin" title="Admin panel"','href="/studio/crm" title="CRM"').replace('id="admin">Admin panel','id="admin" hidden>Admin panel')
        return HTMLResponse(html,headers={**PRIVATE,'Content-Security-Policy':POLICY.replace('NONCE',nonce)})

    @router.get('/register')
    @router.post('/register')
    async def register(request: Request,background: BackgroundTasks):
        from voucher_book import record,summary
        from auth_store import StaffStore
        admin=valid(request,'admin')
        actor='Admin' if admin else 'Staff' if valid(request,'staff') else ''
        report_actor=['admin','Administrator'] if admin else ['shared-staff','Shared staff login']
        try:
            if not actor:
                who=guard.verify(request,'managed')
                if who:
                    user=next((u for u in await StaffStore().list() if u['id']==who and u['active']),None)
                    if user:
                        actor='Staff · '+user['username']
                        report_actor=account_actor(user)
            if not actor:
                return failure('Sign in to Voucher Studio again.',401)
            if request.method=='GET':
                state,_=await load(True)
                rows=state.get('voucherBook',[])
                key=request.query_params.get('id')
                if key:
                    row=next((r for r in rows if r['id']==key and admin),None)
                    return reply(row) if row else failure('Booking unavailable.',404)
                return reply(dict(admin=admin,today=datetime.now(ZONE).date().isoformat(),
                    agents=[[a['agency'],a['person']] for a in state.get('agents',[]) if a['channel']=='B2B'],
                    rows=[summary(r) for r in rows] if admin and not request.query_params.get('brief') else []))
            expected=str(request.base_url).rstrip('/').replace('http://','https://')
            if request.headers.get('origin')!=expected or request.headers.get('x-wn-crm')!='1':
                return failure('Invalid request.',403)
            request.state.operation='Voucher register'
            payload=json.loads(await limited_body(request,125000))
            state,revision=await load()
            state=deepcopy(state)
            row=record(state,payload,actor,datetime.now(ZONE),admin,report_actor)
            async with lock:
                newrev=await storage().write(state,revision)
                cache.update(state=state,revision=newrev,time=time.monotonic())
            background.add_task(storage().backup,state,newrev)
            return reply(summary(row))
        except Conflict:
            cache.clear()
            return failure('Concurrent update. Check history before retrying.',409)
        except TooLarge:
            return failure('Storage limit reached. Booking not saved.',413)
        except ValidationError as exc:
            return failure('Check '+str(exc.errors()[0]['loc'][0])+'.')
        except (KeyError,TypeError,AttributeError,json.JSONDecodeError):
            return failure('Invalid booking fields.')
        except ValueError as exc:
            return failure(str(exc)[:150])
        except Exception:
            return failure('Cannot verify save. Check history before retrying.',503)

    @router.get('/staff-report')
    @router.get('/staff-report/export')
    async def staff_report(request: Request):
        if not valid(request,'admin'):
            return failure('Admin sign-in required.',401)
        try:
            start,end=report_range(request.query_params.get('start'),request.query_params.get('end'),datetime.now(ZONE).date())
            from auth_store import StaffStore
            state,_=await load(True)
            report=build_report(state,await StaffStore().list(),start,end,guard.recent())
            if request.url.path.endswith('/export'):
                return Response(export_report(report,request.query_params.get('staff','')),media_type='text/csv',headers={**PRIVATE,'Content-Disposition':'attachment; filename=staff-report.csv'})
            return reply(report)
        except ValueError:
            return failure('Check report dates.')
        except Exception as exc:
            logger.error('Staff report unavailable (%s)',type(exc).__name__)
            return failure('Staff report unavailable. Please retry.',503)

    @router.get('/manager/{manager}')
    async def manager_report(request: Request, manager: str):
        if not valid(request,'admin'):
            return failure('Admin sign-in required.',401)
        if manager not in ('orion','ledger'):
            return failure('Manager unavailable.',404)
        try:
            from crm_managers import report, page_html
            state,_=await load(True)
            html=page_html(report(state,datetime.now(ZONE).date()),manager)
            return HTMLResponse(html,headers={**PRIVATE,'Content-Security-Policy':POLICY})
        except Exception as exc:
            logger.error('Manager report unavailable (%s)',type(exc).__name__)
            return failure('Manager report unavailable. Please retry.',503)

    @router.get('/security')
    async def security(request: Request):
        if not valid(request,'admin'):
            return failure('Admin sign-in required.',401)
        return reply({'events':guard.recent()})

    @router.get('/data')
    async def workspace(request: Request):
        role=await access(request)
        if not role:
            return failure('CRM sign-in required.',401)
        try:
            state,revision=await load(True)
            return reply({**workspace_data(state,revision,role),'hotels':HOTELS,'currencies':CURRENCY,
                          'regions':REGIONS,'alerts':sum(1 for e in guard.recent() if e['alert']) if role=='admin' else 0,'today':datetime.now(ZONE).date().isoformat()})
        except Exception as exc:
            logger.error('CRM read unavailable (%s)',type(exc).__name__)
            return failure('Could not load private storage. Retry in a moment.',503)

    @router.post('/api')
    async def command(request: Request, background: BackgroundTasks):
        role=await access(request)
        if not role:
            return failure('Session expired. Sign in again in another tab, then retry.',401)
        expected=str(request.base_url).rstrip('/').replace('http://','https://')
        if request.headers.get('origin')!=expected or request.headers.get('x-wn-crm')!='1':
            return failure('Please open the CRM in the secure portal.',403)
        try:
            if request.headers.get('content-type','').split(';')[0]=='application/pdf':
                request.state.operation='Extract itinerary PDF'
                if pdf_lock.locked() or not guard.allowed('pdf',10):
                    return failure('PDF reader busy. Retry shortly or paste text.',429)
                async with pdf_lock:
                    data=await limited_body(request,4_000_000)
                    if not data.startswith(b'%PDF-'):
                        return failure('Select a PDF file.')
                    try:
                        result=await asyncio.to_thread(read_pdf,data)
                    except Exception:
                        return failure('Could not read this file. Paste the itinerary text.')
                    return reply(result,400 if 'error' in result else 200)
            if request.headers.get('content-type','').startswith('application/octet-stream'):
                if role!='admin':
                    return failure('Only administrators can import supplier rates.',403)
                supplier=request.query_params.get('supplier','').strip()[:100]
                if not supplier:
                    raise Problem('Enter a supplier name.')
                raw=await limited_body(request,4_000_000)
                try:
                    return reply(await asyncio.to_thread(parse_rates,raw,supplier))
                except Exception:
                    raise Problem('Use one of the supported Excel layouts or a Rates tab. Check the size and workbook format.')
            if request.headers.get('content-type','').split(';')[0].strip()!='application/json':
                return failure('JSON required.',415)
            body=json.loads(await limited_body(request,1_600_000))
            action=body['action']
            if role!='admin' and action not in ('operations','followUp','voucher','saveAgent','calculate','quote','save','status'):
                request.state.operation='Blocked staff command'
                return failure('Only administrators can manage supplier rates or shared settings.',403)
            if action in ('operations','followUp','voucher','saveAgent','calculate','quote','save','status','approveRates','importRates','editRate','saveLearningRule'):
                request.state.operation=action
                if action in ('save','status') and body.get('status') in ('Enquiry','Costing','Approved','Sent','Confirmed','Closed','Cancelled'):
                    request.state.operation+=' '+body['status']
            state,revision=await load()
            if body['revision']!=revision:
                raise Conflict()
            now=datetime.now(ZONE)
            if action=='calculate':
                return reply(calculate(Job.model_validate(body['job']),state['rates'],now.date()))
            if action in ('quote','voucher'):
                entry=next((j for j in state['jobs'] if j['job']['id']==body['id']),None)
                if not entry or entry['status'] not in ('Approved','Sent','Confirmed'):
                    raise Problem('This quote has not been approved.')
                return reply(voucher_payload(entry) if action=='voucher' else quote_payload(entry))
            state=deepcopy(state)
            focus=None
            if action=='saveAgent':
                focus=save_agent(state,body)
            elif action=='saveLearningRule':
                try:
                    focus=save_rule(state,body,now)
                except ValueError as exc:
                    raise Problem(str(exc))
            elif action=='save':
                focus=save_case(state,body,now)
            elif action in ('operations','followUp'):
                update_work(state,body,now)
            elif action=='status':
                change_status(state,body,now)
            elif action in ('approveRates','importRates','editRate'):
                revise_rates(state,body,now)
            else:
                raise Problem('Unknown command.')
            if action in ('save','status','operations','followUp'):
                key=focus if action=='save' else body['id']
                entry=next(j for j in state['jobs'] if j['job']['id']==key)
                actor=request.state.crm_actor
                if action=='save':
                    if len(entry['history'])==1 and not entry.get('staffEvents') and 'staffEvents' not in entry:
                        record_activity(entry,actor,'Created',now)
                    record_activity(entry,actor,'Saved',now)
                    if entry['status'] in ('Costing','Approved'):
                        record_activity(entry,actor,'Costing',now)
                    if entry['status']=='Approved':
                        record_activity(entry,actor,'Approved',now)
                elif action=='status':
                    stage=entry['status']
                    if stage!='Confirmed' or not any(h[0]=='Confirmed' for h in entry['history'][:-1]):
                        record_activity(entry,actor,stage,now)
                    else:
                        record_activity(entry,actor,'Payment update',now)
                else:
                    record_activity(entry,actor,'Follow-up' if action=='followUp' else 'Operations',now)
            async with lock:
                newrev=await storage().write(state,revision)
                cache.update(state=state,revision=newrev,time=time.monotonic())
            background.add_task(storage().backup,state,newrev)
            return reply({**workspace_data(state,newrev,role),'focus':focus})
        except Conflict:
            return failure('Another session changed the workspace. Reload before saving again.',409)
        except TooLarge:
            return failure('Storage or file limit reached. No data was replaced.',413)
        except Problem as exc:
            return failure(str(exc))
        except ValidationError as exc:
            err=exc.errors()[0]
            return failure('Check '+' / '.join(map(str,err['loc']))+'. '+err['msg'])
        except (KeyError,TypeError,ValueError,AttributeError):
            return failure('Check the selected values and try again.')
        except Exception as exc:
            logger.error('CRM operation unavailable (%s)',type(exc).__name__)
            return failure('Could not confirm the change. Refresh and check your saved records.',503)
    return router

