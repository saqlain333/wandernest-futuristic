import os, json, re
import groq
from pathlib import Path
from collections import deque
from time import monotonic
from threading import Lock

# Process-wide upstream budget; does not trust client-supplied IP headers.
_budget = deque()
_budget_lock = Lock()
def reserve_request():
    with _budget_lock:
        now = monotonic()
        while _budget and now - _budget[0] >= 60:
            _budget.popleft()
        if len(_budget) >= 30:
            return False
        _budget.append(now)
        return True


CATALOGUE = json.loads((Path(__file__).resolve().parent.parent / 'prototype/data/voucher-packages.json').read_text())['packages']
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI()
origin = os.getenv("TRAVEL_CHAT_ORIGIN", "https://wandernest-dmc-preview.onrender.com")
app.add_middleware(CORSMiddleware, allow_origins=[origin], allow_methods=["POST"], allow_headers=["Content-Type"])

@app.get("/health")
def health():
    return {"ready": bool(os.getenv("GROQ_API_KEY") and os.getenv("GROQ_MODEL")), "service": "travel-ai"}

@app.post("/chat")
async def chat(request: Request):
    if request.headers.get("origin") != origin:
        return JSONResponse({"error": "Origin not allowed"}, 403)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw) > 64000:
            return JSONResponse({"error": "Request too large"}, 413)
    try:
        messages = json.loads(raw)["messages"]
        assert isinstance(messages, list) and 1 <= len(messages) <= 12
        assert all(isinstance(m, dict) and m.get("role") in ("user", "assistant") and isinstance(m.get("content"), str) and len(m["content"]) <= (12000 if m["role"] == "assistant" else 3000) for m in messages)
        assert messages[-1]["role"] == "user"
    except (ValueError, KeyError, TypeError, AssertionError):
        return JSONResponse({"error": "Invalid conversation"}, 400)
    key, model = os.getenv("GROQ_API_KEY"), os.getenv("GROQ_MODEL")
    if not key or not model:
        return JSONResponse({"error": "Model not configured"}, 503)
    if not reserve_request():
        return JSONResponse({'error': 'Request limit reached'}, 429, headers={'Retry-After': '60'})
    query = " ".join(m["content"] for m in messages if m["role"] == "user").lower()
    references = [{"country": p["country"], "route": p["route"], "days": p["days"], "status": p.get("status", "")} for p in CATALOGUE if p.get("country", "").lower() in query and p.get("country") and not any(w in p.get("status", "").lower() for w in ("partial", "pending", "inconsistent", "inferred", "unconfirmed"))][:3]
    try:
        async with groq.AsyncGroq(api_key=key, base_url="https://api.groq.com/", timeout=30, max_retries=0) as client:
            result = await client.chat.completions.create(
                model=model, messages=[{"role":"system","content":"You are WanderNest DMC travel assistant. Reply in Hindi, Hinglish or English. Only travel topics. No pricing. Use catalogue reference data, choose cities and allocate nights, provide day-wise plans. Availability requires confirmation. Never invent live information or claim changes were applied. " + json.dumps(references, ensure_ascii=False)[:12000]}] + messages,
                max_tokens=3500, temperature=0.4)
            reply = (result.choices[0].message.content or "").strip()
            if not reply:
                raise ValueError("empty reply")
            return {"reply": reply}
    except groq.APIStatusError as exc:
        print("Groq upstream HTTP status:", exc.status_code, flush=True)
        print("Groq request path:", exc.response.request.url.path, flush=True)
        body = exc.response.text
        match = re.search(r"error code:\s*(\d{4})\b", body[:8192], re.I)
        category = "edge-" + match.group(1) if match else "non-json"
        try:
            error = exc.response.json().get("error", {})
            code = error.get("code") or error.get("type") or "unknown"
            if isinstance(code, str) and re.fullmatch(r"[a-zA-Z0-9_-]{1,80}", code):
                category = code
        except (ValueError, AttributeError, TypeError):
            pass
        print("Groq error category:", category, flush=True)
        return JSONResponse({"error":"Model temporarily unavailable"}, 429 if exc.status_code == 429 else 502)
    except Exception as exc:
        print("Groq upstream exception type:", type(exc).__name__, flush=True)
        return JSONResponse({"error":"Model temporarily unavailable"}, 502)


# Staff-only editor. Browser HTTP Basic authentication over hosted HTTPS.
# Fail closed until a strong deployment secret is configured.
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi import Depends, HTTPException
import secrets
_studio_auth = HTTPBasic(auto_error=False)

@app.get("/studio", response_class=HTMLResponse, include_in_schema=False)
async def studio(request: Request, credentials: HTTPBasicCredentials = Depends(_studio_auth)):
    if await managed_session_valid(request) or session_valid(request, "staff"):
        credentials = HTTPBasicCredentials(username=os.getenv("VOUCHER_STUDIO_USER", "staff"), password=os.getenv("VOUCHER_STUDIO_PASSWORD", ""))
    elif credentials is None:
        return RedirectResponse("/studio/login", status_code=303)
    password = os.getenv("VOUCHER_STUDIO_PASSWORD", "")
    if len(password) < 8:
        raise HTTPException(503, "Staff access is not configured")
    username = os.getenv("VOUCHER_STUDIO_USER", "staff")
    valid_user = credentials is not None and secrets.compare_digest(credentials.username.encode(), username.encode())
    valid_password = credentials is not None and secrets.compare_digest(credentials.password.encode(), password.encode())
    if not (valid_user and valid_password):
        raise HTTPException(401, "Staff authentication required", headers={"WWW-Authenticate": 'Basic realm="WanderNest Studio"'})
    page = Path(__file__).resolve().parent.parent / "operations/voucher-studio.html"
    return HTMLResponse(page.read_text(encoding="utf-8").replace("</body>", '<form method="post" action="/studio/logout" class="no-print" style="position:fixed;top:8px;right:8px;z-index:1000"><button type="submit">Logout</button></form></body>'), headers={"Cache-Control":"no-store","X-Robots-Tag":"noindex, nofollow","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"})



from flight_lookup import lookup_flight, FlightLookupError

@app.post("/studio/flight-lookup", include_in_schema=False)
async def studio_flight_lookup(request: Request, credentials: HTTPBasicCredentials = Depends(_studio_auth)):
    headers = {"Cache-Control": "no-store"}
    staff_password = os.getenv("VOUCHER_STUDIO_PASSWORD", "")
    basic_valid = bool(credentials and len(staff_password)>=8 and
        secrets.compare_digest(credentials.username.encode(), os.getenv("VOUCHER_STUDIO_USER","staff").encode()) and
        secrets.compare_digest(credentials.password.encode(), staff_password.encode()))
    if not (basic_valid or session_valid(request, "staff") or await managed_session_valid(request)):
        return JSONResponse({"error":"Staff login required."}, 401, headers=headers)
    if request.headers.get("origin") != str(request.base_url).rstrip("/").replace("http://","https://"):
        return JSONResponse({"error":"Invalid origin."}, 403, headers=headers)
    raw = bytearray()
    async for chunk in request.stream():
        raw.extend(chunk)
        if len(raw)>1024:
            return JSONResponse({"error":"Request too large."}, 413, headers=headers)
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise ValueError()
        options = await lookup_flight(data.get("number",""), data.get("date",""), data.get("role",""), data.get("airport",""))
        return JSONResponse({"options":options}, headers=headers)
    except FlightLookupError as exc:
        return JSONResponse({"error":str(exc)}, exc.status, headers=headers)
    except (ValueError, TypeError):
        return JSONResponse({"error":"Invalid flight lookup."}, 400, headers=headers)



# Opt-in, time-limited production smoke test. No new public endpoints or guest data.
@app.on_event("startup")
async def flight_smoke_startup():
    # Only enabled for an explicitly requested diagnostic window.
    import time, asyncio, httpx
    from datetime import datetime, timezone
    until = os.getenv("VOUCHER_FLIGHT_SMOKE_UNTIL", "")
    if not until.isdigit() or not (0 < int(until) - time.time() <= 900):
        return
    if not os.getenv("TAVILY_API_KEY", "").strip():
        print("VOUCHER_FLIGHT_SMOKE missing_provider_key", flush=True)
        return
    async def run():
        try:
            day = datetime.now(timezone.utc).date().isoformat()
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                         base_url="https://smoke.invalid",
                                         auth=(os.getenv("VOUCHER_STUDIO_USER","staff"),
                                               os.getenv("VOUCHER_STUDIO_PASSWORD",""))) as client:
                result = await client.post("/studio/flight-lookup", headers={"Origin":"https://smoke.invalid"},
                                           json={"number":"AI2356","date":day,"role":"Arrival","airport":"DEL"})
            if result.status_code != 200:
                # Read only the documented account quota fields for diagnosis; never log credentials.
                if "quota or account plan" in str(result.json().get("error","")):
                    async with httpx.AsyncClient(timeout=15,follow_redirects=False) as client:
                        info = await client.get("https://api.tavily.com/usage",headers={"Authorization":"Bearer "+os.getenv("TAVILY_API_KEY","")})
                    if info.status_code==200:
                        payload=info.json()
                        for group,fields in (("account",("current_plan","plan_usage","plan_limit","paygo_usage","paygo_limit")),("key",("usage","limit"))):
                            obj=payload.get(group,{})
                            if isinstance(obj,dict):
                                report={}
                                for f in fields:
                                    v=obj.get(f)
                                    if f=="current_plan":
                                        report[f]=v if isinstance(v,str) and re.fullmatch(r"[A-Za-z _-]{1,30}",v) else "[unknown]"
                                    else:
                                        report[f]=v if type(v) in (int,float) or v is None else "[non-numeric]"
                                print("VOUCHER_FLIGHT_QUOTA "+group+"="+json.dumps(report),flush=True)
                print("VOUCHER_FLIGHT_SMOKE status="+str(result.status_code)+" message="+str(result.json().get("error",""))[:160], flush=True)
                return
            options = result.json().get("options", [])
            safe = [{k:item.get(k) for k in ("number","date","airport","time","source")} for item in options]
            print("VOUCHER_FLIGHT_SMOKE status=200 options="+json.dumps(safe), flush=True)
        except Exception as exc:
            print("VOUCHER_FLIGHT_SMOKE exception="+type(exc).__name__, flush=True)
    asyncio.create_task(run())

@app.get("/studio/admin", response_class=HTMLResponse, include_in_schema=False)
def studio_admin(request: Request, credentials: HTTPBasicCredentials = Depends(_studio_auth)):
    if session_valid(request, "admin"):
        credentials = HTTPBasicCredentials(username=os.getenv("VOUCHER_ADMIN_USER", "Admin"), password=os.getenv("VOUCHER_ADMIN_PASSWORD", ""))
    elif credentials is None:
        return RedirectResponse("/studio/login?role=admin", status_code=303)
    username = os.getenv("VOUCHER_ADMIN_USER", "Admin")
    password = os.getenv("VOUCHER_ADMIN_PASSWORD", "")
    if len(password) < 8:
        raise HTTPException(503, "Admin access is not configured")
    if not credentials or not secrets.compare_digest(credentials.username.encode(), username.encode()) or not secrets.compare_digest(credentials.password.encode(), password.encode()):
        raise HTTPException(401, "Admin authentication required", headers={"WWW-Authenticate": 'Basic realm="WanderNest Admin"'})
    return HTMLResponse("""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WanderNest Admin</title><style>html{min-height:100%;background:#071b23}body{box-sizing:border-box;max-width:1100px;margin:40px auto!important;background:linear-gradient(135deg,#102f38,#081d27)!important;border:1px solid #bca77b55;border-radius:24px;box-shadow:0 20px 80px #0005;color:#e9d7b4!important;animation:enter .55s ease-out}h1{letter-spacing:-.035em;font-size:clamp(26px,5vw,42px);padding-bottom:18px;border-bottom:1px solid #c9ad7855}h2{font-weight:500}a,button{display:inline-block;padding:10px 16px;border:1px solid #c9ad7877;border-radius:10px;background:#183b43;color:#f2dfb9!important;text-decoration:none;cursor:pointer;transition:background .2s,transform .2s}a:hover,button:hover{background:#29525a;transform:translateY(-2px)}input{box-sizing:border-box;max-width:100%;padding:12px;border-radius:9px;border:1px solid #55747a;background:#071e28;color:#fff}form{margin:14px 0}li{list-style:none;padding:18px;margin:12px 0;background:#ffffff08;border:1px solid #ffffff16;border-radius:14px}ul{padding:0}button{margin:4px}a:focus-visible,button:focus-visible,input:focus-visible{outline:2px solid #e9d7b4;outline-offset:3px}@keyframes enter{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:translateY(0)}}@media(max-width:600px){body{margin:12px!important;padding:18px!important}li{padding:12px}input{width:100%}}@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important;transform:none!important}}</style><body style="background:#102b30;color:#e6d0a6;font:16px system-ui;padding:32px"><h1>WanderNest Admin Panel</h1><form method="post" action="/studio/logout" class="no-print"><button type="submit">Logout</button></form><p>Administrator authenticated.</p><h2>Staff management</h2><p><a style="color:inherit" href="/studio/admin/users">Manage staff accounts</a></p><a style="color:inherit" href="/studio">Open Voucher Studio</a></body></html>""", headers={"Cache-Control":"no-store","X-Robots-Tag":"noindex, nofollow","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})


import hmac, hashlib, time
from urllib.parse import parse_qs

def role_secret(role):
    return os.getenv("VOUCHER_ADMIN_PASSWORD" if role=="admin" else "VOUCHER_STUDIO_PASSWORD", "")
def session_valid(request, role):
    token=request.cookies.get("wn_"+role,"")
    try:
        expiry,nonce,signature=token.split(".")
        key=role_secret(role)
        return len(key)>=8 and int(expiry)>time.time() and hmac.compare_digest(signature,hmac.new(key.encode(),(role+"."+expiry+"."+nonce).encode(),hashlib.sha256).hexdigest())
    except (ValueError,TypeError):
        return False

@app.get("/studio/login", response_class=HTMLResponse, include_in_schema=False)
def studio_login(role: str="staff", error: str=""):
    role="admin" if role=="admin" else "staff"
    page=Path(__file__).resolve().parent.parent/"operations/studio-login.html"
    return HTMLResponse(page.read_text().replace("ROLE_VALUE",role).replace("ERROR_VALUE","Incorrect credentials or temporarily unavailable." if error else ""),headers={"Cache-Control":"no-store","X-Frame-Options":"DENY","X-Robots-Tag":"noindex, nofollow","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})

@app.post("/studio/login", include_in_schema=False)
async def studio_signin(request: Request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/").replace("http://","https://"):
        raise HTTPException(403,"Invalid origin")
    raw=await request.body()
    if len(raw)>4096: raise HTTPException(413,"Request too large")
    fields=parse_qs(raw.decode("utf-8",errors="replace"))
    role="admin" if fields.get("role",[""])[0]=="admin" else "staff"
    username=os.getenv("VOUCHER_ADMIN_USER","Admin") if role=="admin" else os.getenv("VOUCHER_STUDIO_USER","staff")
    key=role_secret(role)
    if not reserve_request(): raise HTTPException(429,"Try again later")
    if len(key)<8 or not secrets.compare_digest(fields.get("username",[""])[0].encode(),username.encode()) or not secrets.compare_digest(fields.get("password",[""])[0].encode(),key.encode()):
        if role=="staff" and os.getenv("AUTH_GITHUB_TOKEN"):
            try:
                uid=await StaffStore().authenticate(fields.get("username",[""])[0],fields.get("password",[""])[0])
                if uid:
                    expiry=str(int(time.time())+28800)
                    payload=uid+"."+expiry
                    sig=hmac.new(managed_key(),payload.encode(),hashlib.sha256).hexdigest()
                    response=RedirectResponse("/studio",303)
                    response.set_cookie("wn_managed",payload+"."+sig,max_age=28800,secure=True,httponly=True,samesite="strict",path="/studio")
                    return response
            except Exception:
                raise HTTPException(503,"Staff storage unavailable")
        return RedirectResponse("/studio/login?role="+role+"&error=1",303)
    expiry=str(int(time.time())+28800); nonce=secrets.token_hex(24)
    signature=hmac.new(key.encode(),(role+"."+expiry+"."+nonce).encode(),hashlib.sha256).hexdigest()
    response=RedirectResponse("/studio/admin" if role=="admin" else "/studio",303)
    response.set_cookie("wn_"+role,expiry+"."+nonce+"."+signature,max_age=28800,secure=True,httponly=True,samesite="strict",path="/studio")
    return response


from auth_store import StaffStore
from html import escape

def managed_key():
    return hashlib.sha256(os.environ["AUTH_GITHUB_TOKEN"].encode()+b":wandernest-managed-session").digest()

async def managed_session_valid(request):
    try:
        uid,expiry,sig=request.cookies.get("wn_managed","").split(".")
        if int(expiry)<=time.time() or not hmac.compare_digest(sig,hmac.new(managed_key(),(uid+"."+expiry).encode(),hashlib.sha256).hexdigest()):
            return False
        return any(u["id"]==uid and u["active"] for u in await StaffStore().list())
    except Exception:
        return False

@app.get("/studio/admin/users",include_in_schema=False)
async def manage_users(request: Request):
    if not session_valid(request,"admin"):
        return RedirectResponse("/studio/login?role=admin",303)
    try:
        users=await StaffStore().list()
    except Exception:
        raise HTTPException(503,"Staff storage unavailable")
    rows="".join('<li><strong>'+escape(u["assigned_to"])+' — '+escape(u["username"])+'</strong> ('+("Active" if u["active"] else "Inactive")+')<form method="post" action="/studio/admin/users/update"><input type="hidden" name="uid" value="'+escape(u["id"],quote=True)+'"><input name="value" placeholder="New name or password" type="password" autocomplete="new-password"><button name="action" value="rename">Edit name</button><button name="action" value="reset">Reset password</button><button name="action" value="toggle">Activate / deactivate</button><button name="action" value="delete">Delete</button></form></li>' for u in users)
    return HTMLResponse('<html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>WanderNest Staff Management</title><style>html{min-height:100%;background:#071b23}body{box-sizing:border-box;max-width:1100px;margin:40px auto!important;background:linear-gradient(135deg,#102f38,#081d27)!important;border:1px solid #bca77b55;border-radius:24px;box-shadow:0 20px 80px #0005;color:#e9d7b4!important;animation:enter .55s ease-out}h1{letter-spacing:-.035em;font-size:clamp(26px,5vw,42px);padding-bottom:18px;border-bottom:1px solid #c9ad7855}h2{font-weight:500}a,button{display:inline-block;padding:10px 16px;border:1px solid #c9ad7877;border-radius:10px;background:#183b43;color:#f2dfb9!important;text-decoration:none;cursor:pointer;transition:background .2s,transform .2s}a:hover,button:hover{background:#29525a;transform:translateY(-2px)}input{box-sizing:border-box;max-width:100%;padding:12px;border-radius:9px;border:1px solid #55747a;background:#071e28;color:#fff}form{margin:14px 0}li{list-style:none;padding:18px;margin:12px 0;background:#ffffff08;border:1px solid #ffffff16;border-radius:14px}ul{padding:0}button{margin:4px}a:focus-visible,button:focus-visible,input:focus-visible{outline:2px solid #e9d7b4;outline-offset:3px}@keyframes enter{from{opacity:0;transform:translateY(12px)}to{opacity:1;transform:translateY(0)}}@media(max-width:600px){body{margin:12px!important;padding:18px!important}li{padding:12px}input{width:100%}}@media(prefers-reduced-motion:reduce){*,*::before,*::after{animation:none!important;transition:none!important;transform:none!important}}</style><body style="background:#102b30;color:#e6cfa4;font:16px system-ui;padding:24px"><h1>Staff accounts</h1><form method="post" action="/studio/logout" class="no-print"><button type="submit">Logout</button></form><p>'+str(len(users))+'/10 accounts</p><ul>'+rows+'</ul><form method="post"><p>Assigned to <input name="assigned_to" required maxlength="100"></p><p>Username <input name="username" required maxlength="40"></p><p>Password <input name="password" type="password" minlength="8" maxlength="128" required></p><button>Create user</button></form><p><a style="color:inherit" href="/studio/admin">Back</a></p></body></html>',headers={"Cache-Control":"no-store","X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"})

@app.post("/studio/admin/users",include_in_schema=False)
async def create_staff(request: Request):
    if not session_valid(request,"admin") or request.headers.get("origin")!=str(request.base_url).rstrip("/").replace("http://","https://"):
        raise HTTPException(403,"Forbidden")
    raw=await request.body()
    if len(raw)>4096: raise HTTPException(413,"Request too large")
    f=parse_qs(raw.decode("utf-8",errors="replace"))
    try:
        await StaffStore().create(*(f.get(k,[""])[0] for k in ("assigned_to","username","password")))
    except ValueError:
        raise HTTPException(400,"Invalid details, duplicate username or account limit")
    except Exception:
        raise HTTPException(503,"Staff storage unavailable")
    return RedirectResponse("/studio/admin/users",303)


@app.post("/studio/admin/users/update",include_in_schema=False)
async def update_staff(request: Request):
    if not session_valid(request,"admin") or request.headers.get("origin")!=str(request.base_url).rstrip("/").replace("http://","https://"):
        raise HTTPException(403,"Forbidden")
    raw=await request.body()
    if len(raw)>4096: raise HTTPException(413,"Request too large")
    f=parse_qs(raw.decode("utf-8",errors="replace"))
    try:
        await StaffStore().update(*(f.get(k,[""])[0] for k in ("uid","action","value")))
    except ValueError:
        raise HTTPException(400,"Invalid account operation")
    except Exception:
        raise HTTPException(503,"Staff storage unavailable")
    return RedirectResponse("/studio/admin/users",303)


@app.post("/studio/logout",include_in_schema=False)
def studio_logout(request: Request):
    if request.headers.get("origin") != str(request.base_url).rstrip("/").replace("http://","https://"):
        raise HTTPException(403,"Invalid origin")
    response=RedirectResponse("/studio/login",303,headers={"Cache-Control":"no-store"})
    for cookie in ("wn_staff","wn_admin","wn_managed"):
        response.delete_cookie(cookie,path="/studio",secure=True,httponly=True,samesite="strict")
    return response


