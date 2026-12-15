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
from fastapi.responses import HTMLResponse
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi import Depends, HTTPException
import secrets
_studio_auth = HTTPBasic(auto_error=False)

@app.get("/studio", response_class=HTMLResponse, include_in_schema=False)
def studio(credentials: HTTPBasicCredentials = Depends(_studio_auth)):
    password = os.getenv("VOUCHER_STUDIO_PASSWORD", "")
    if len(password) < 24:
        raise HTTPException(503, "Staff access is not configured")
    username = os.getenv("VOUCHER_STUDIO_USER", "staff")
    valid_user = credentials is not None and secrets.compare_digest(credentials.username.encode(), username.encode())
    valid_password = credentials is not None and secrets.compare_digest(credentials.password.encode(), password.encode())
    if not (valid_user and valid_password):
        raise HTTPException(401, "Staff authentication required", headers={"WWW-Authenticate": 'Basic realm="WanderNest Studio"'})
    page = Path(__file__).resolve().parent.parent / "operations/voucher-studio.html"
    return HTMLResponse(page.read_text(encoding="utf-8"), headers={"Cache-Control":"no-store","X-Robots-Tag":"noindex, nofollow","X-Frame-Options":"DENY","Referrer-Policy":"no-referrer","X-Content-Type-Options":"nosniff","Content-Security-Policy":"default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"})


# Optional flight schedule provider; never infer a schedule from an AI answer.
from datetime import date
from urllib.request import urlopen
from urllib.parse import urlencode
@app.get("/studio/flight", include_in_schema=False)
def studio_flight(number: str, day: date, credentials: HTTPBasicCredentials = Depends(_studio_auth)):
    studio(credentials)
    number = number.strip().upper().replace(" ", "")
    if not re.fullmatch(r"[A-Z0-9]{2}[0-9]{1,4}[A-Z]?", number):
        raise HTTPException(400, "Invalid flight number")
    key = os.getenv("AVIATIONSTACK_API_KEY")
    if not key:
        return JSONResponse({"error":"Flight lookup not configured. Enter ticket details manually."}, 503)
    if not reserve_request():
        raise HTTPException(429, "Lookup limit reached")
    try:
        query = urlencode({"access_key":key,"flight_iata":number,"flight_date":day.isoformat()})
        with urlopen("https://api.aviationstack.com/v1/flights?"+query, timeout=12) as response:
            data = json.loads(response.read(1000000))
        matches = [f for f in data.get("data",[]) if f.get("flight_date")==day.isoformat() and f.get("flight",{}).get("iata")==number]
        if len(matches)!=1:
            raise HTTPException(404, "No unique flight found. Enter ticket details manually.")
        f=matches[0]
        return {"number":number,"date":day.isoformat(),"source":"aviationstack","departure":{k:f["departure"].get(k) for k in ("airport","iata","scheduled","terminal")},"arrival":{k:f["arrival"].get(k) for k in ("airport","iata","scheduled","terminal")}}
    except HTTPException:
        raise
    except Exception:
        raise HTTPException(502, "Flight lookup unavailable. Enter ticket details manually.")
