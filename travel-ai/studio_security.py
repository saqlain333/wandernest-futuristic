"""Bounded per-process controls for the single-worker operations service."""
from collections import deque
from datetime import datetime, timezone
import hashlib
import hmac
import logging
import os
import secrets
import time
from threading import Lock

from fastapi.responses import JSONResponse

log=logging.getLogger('uvicorn.error')
events=deque(maxlen=300)
limits={}
failures=deque(maxlen=50)
revoked={}
lock=Lock()
IDLE=3600
MAX_AGE=28800


def audit(action,actor='anonymous',status=200,alert=False):
    event=dict(time=datetime.now(timezone.utc).isoformat(timespec='seconds'),
               action=action,actor=actor,status=status,alert=alert)
    with lock:
        events.appendleft(event)
    (log.warning if alert else log.info)('Studio audit %s',event)


def recent():
    with lock:
        return list(events)


def allowed(bucket,limit,now=None):
    now=time.monotonic() if now is None else now
    with lock:
        q=limits.setdefault(bucket,deque())
        while q and q[0]<=now-60:
            q.popleft()
        if len(q)>=limit:
            return False
        q.append(now)
        return True


def rejected(request):
    path=request.url.path
    if request.method not in ('HEAD','GET','POST','OPTIONS'):
        return JSONResponse({'error':'Method unavailable'},405)
    if not path.startswith('/studio') and path!='/chat':
        return None
    if request.method=='POST':
        maximum=6_000_000 if path=='/studio/import-voucher' else 4_000_000 if path=='/studio/crm/api' else 128000
        length=request.headers.get('content-length','0')
        if not length.isdigit() or len(length)>9 or int(length)>maximum:
            return JSONResponse({'error':'Request too large'},413)
    if path=='/studio/login' and request.method=='POST':
        key,limit='login',24
    elif request.headers.get('authorization') and path.startswith('/studio'):
        key,limit='basic',45
    elif path=='/chat':
        key,limit='chat',60
    elif path.startswith('/studio/crm'):
        key,limit=('read',90) if request.method=='GET' else ('costing',300)
    else:
        key,limit='studio',240
    if not allowed(key,limit):
        if allowed('alerts',3):
            audit('rate limit '+key,status=429,alert=True)
        return JSONResponse({'error':'Request limit reached. Retry in a minute.'},429,
                            headers={'Retry-After':'60','Cache-Control':'no-store'})
    return None


def failed_login(role):
    now=time.monotonic()
    with lock:
        failures.append(now)
        alert=sum(x>now-300 for x in failures)>=5
        if alert:
            failures.clear()
    audit('Repeated failed sign-ins' if alert else 'Failed sign-in',role,401,alert)


def signing_key(role):
    # Separate domain and role. Rotating either secret invalidates existing sessions.
    name={'admin':'VOUCHER_ADMIN_PASSWORD','staff':'VOUCHER_STUDIO_PASSWORD',
          'managed':'AUTH_GITHUB_TOKEN'}[role]
    credential=os.getenv(name,'')
    if len(credential)<8:
        return None
    root=os.getenv('CRM_DATA_KEY') or credential
    return hmac.digest(root.encode(),('studio/session/v2/'+role+'/'+credential).encode(),'sha256')


def issue(response,role,subject='user',expiry=None,nonce=None):
    now=int(time.time())
    expiry=expiry or now+MAX_AGE
    payload=f'{subject}.{expiry}.{now}.{nonce or secrets.token_hex(24)}'
    sig=hmac.new(signing_key(role),payload.encode(),hashlib.sha256).hexdigest()
    response.set_cookie('wn_'+role,payload+'.'+sig,max_age=max(0,expiry-now),
                        secure=True,httponly=True,samesite='strict',path='/studio')


def verify(request,role):
    try:
        token=request.cookies['wn_'+role]
        payload,sig=token.rsplit('.',1)
        subject,end,seen,nonce=payload.split('.')
        now=int(time.time())
        key=signing_key(role)
        if not key or not hmac.compare_digest(sig,hmac.new(key,payload.encode(),hashlib.sha256).hexdigest()):
            return None
        if not 0<=now-int(seen)<IDLE or not now<int(end)<=now+MAX_AGE:
            return None
        with lock:
            if nonce in revoked:
                return None
        request.state.session=(role,subject,int(end),nonce,int(seen))
        return subject
    except (ValueError,TypeError,KeyError):
        return None


def logout(request):
    for role in ('admin','managed','staff'):
        if verify(request,role):
            _,_,expiry,nonce,_=request.state.session
            with lock:
                for old in [n for n,end in revoked.items() if end<=time.time()]:
                    revoked.pop(old,None)
                revoked[nonce]=expiry


def finish(request,response):
    route=getattr(request.scope.get('route'),'path','')
    if not route.startswith('/studio'):
        return
    session=getattr(request.state,'session',None)
    actor='anonymous'
    if session:
        role,subject,end,nonce,seen=session
        actor=role if role!='managed' else 'staff-'+subject[:8]
        if (response.status_code<400 and route not in ('/studio/logout','/studio/login')
                and time.time()-seen>60):
            issue(response,role,subject,end,nonce)
    if request.headers.get('authorization') and response.status_code==401:
        failed_login('basic')
    if route=='/studio/login':
        return
    action=getattr(request.state,'operation',request.method+' '+route)
    if action=='calculate' and response.status_code==200:
        return
    if request.method=='POST' or route in ('/studio','/studio/admin','/studio/crm','/studio/admin/users') or response.status_code>=400:
        audit(action,actor,response.status_code,response.status_code==403)
