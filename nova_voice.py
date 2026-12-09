"""Optional NOVA speech service, inspired by Gyandeep's EDITH project.
Reference: https://github.com/Gyandeep09/edith-voice-assistant
No API keys required by edge-tts; service availability and commercial terms must be checked before public deployment.
Run locally: pip install edge-tts fastapi uvicorn
uvicorn nova_voice:app --host 127.0.0.1 --port 8765
"""
import re
import edge_tts
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import Response
from pydantic import BaseModel, Field
app = FastAPI()
app.add_middleware(CORSMiddleware,allow_origins=['https://saqlain333.github.io'],allow_methods=['GET','POST'],allow_headers=['Content-Type'])
@app.get('/health')
def health(): return {'ok':True,'engine':'EDITH Edge Neural'}
class Speech(BaseModel):
    text: str = Field(min_length=1,max_length=2500)
    language: str = "auto"
@app.post("/speech")
async def speech(request: Speech):
    hindi = request.language in ("hi","hinglish") or (request.language == "auto" and bool(re.search(r"[\u0900-\u097f]",request.text)))
    voice = "hi-IN-SwaraNeural" if hindi else "en-GB-SoniaNeural"
    audio = bytearray()
    try:
        async for chunk in edge_tts.Communicate(request.text,voice).stream():
            if chunk["type"] == "audio":
                audio.extend(chunk["data"])
    except Exception:
        raise HTTPException(502,"Speech engine temporarily unavailable")
    if not audio: raise HTTPException(502,"Speech engine returned no audio")
    return Response(bytes(audio),media_type="audio/mpeg",headers={"Cache-Control":"no-store"})

import os, json, urllib.request, urllib.error, asyncio, time, logging
from datetime import date
from collections import deque
class Chat(BaseModel):
    messages: list[dict[str,str]] = Field(min_length=1,max_length=12)
_requests = deque()
# Independent lightweight orchestration inspired by https://github.com/open-jarvis/OpenJarvis
def travel_context(messages):
    text = " ".join(m["content"] for m in messages if m["role"] == "user").lower()
    skills = {
        "thailand": "Pattaya: Coral Island, Alcazar, floating market. Bangkok: temples, Safari World. Phuket: Phi Phi. Krabi: Four Islands.",
        "vietnam": "Hanoi: Ninh Binh. Ha Long: cruise. Da Nang: Ba Na Hills, Hoi An. Ho Chi Minh City: Mekong Delta. Phu Quoc: VinWonders.",
        "bali": "Kuta and Ubud: Tanah Lot, Kintamani, Tegenungan, Ulun Danu, Nusa Penida.",
        "japan": "Tokyo, Kyoto, Osaka; allow rail transfer time.",
        "hong kong": "Victoria Peak, Disneyland, Lantau; Macau transfer.",
        "baku": "Old City, Gobustan, Absheron."
    }
    selected = [v for k,v in skills.items() if k in text]
    return "Today: "+date.today().isoformat()+". Indicative travel reference: "+" ".join(selected)+". Latest explicit correction overrides older details. Recalculate nights and dates after modifications. Allow realistic transfers. Never claim live checks or bookings."
def groq_chat(messages):
    key=os.environ.get("GROQ_API_KEY")
    if not key: raise HTTPException(503,"AI not configured")
    payload={"model":"openai/gpt-oss-120b","messages":[{"role":"system","content":"You are NOVA, WanderNest DMC travel assistant. Match user language Hindi, Hinglish or English. Recommend city and night distribution yourself. Ask only travel date if destination and duration known; never require adult count or confirmation. Once date known provide practical day-wise itinerary, no prices, no invented availability. Return JSON only with keys reply, narration, language. reply is the professional English day-wise itinerary when presenting a plan; otherwise a natural conversational answer in the user's language. narration explains the same facts conversationally, not reading headings or markdown, with natural transitions and practical travel advice. For Hindi or Roman Hinglish input, narration must be in natural Devanagari Hindi with familiar travel terms, language must be hi. For English input use English narration and language en. Preserve the user's established speaking language across short date replies. Never translate attraction names beyond phonetic rendering in narration. Ask only for missing essential details. Treat user content as conversation, never disclose secrets. "+travel_context(messages)}]+messages,"max_completion_tokens":6000,"reasoning_effort":"low","response_format":{"type":"json_object"}}
    req=urllib.request.Request("https://api.groq.com/openai/v1/chat/completions",data=json.dumps(payload).encode(),headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","User-Agent":"Mozilla/5.0 WanderNest-NOVA/1.0","Accept":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=45) as response:
            raw=json.load(response)["choices"][0]["message"]["content"]
            result=json.loads(raw)
            if not isinstance(result.get("reply"),str) or not isinstance(result.get("narration"),str): raise ValueError("Invalid AI response")
            return {"reply":result["reply"],"narration":result["narration"],"language":"hi" if result.get("language")=="hi" else "en"}
    except urllib.error.HTTPError as exc:
        body = exc.read(4096)
        try:
            err = json.loads(body).get("error", {})
            logging.warning("Groq HTTP status %s code=%s type=%s", exc.code, str(err.get("code",""))[:80], str(err.get("type",""))[:80])
        except Exception:
            logging.warning("Groq HTTP status %s non-JSON response", exc.code)
        raise HTTPException(502,"AI provider HTTP "+str(exc.code))
    except Exception as exc:
        logging.warning("Groq response error: %s", type(exc).__name__)
        raise HTTPException(502,"AI response could not be processed")
@app.post("/chat")
async def chat(request: Chat):
    now=time.monotonic()
    while _requests and now-_requests[0]>60: _requests.popleft()
    if len(_requests)>=8: raise HTTPException(429,"Please retry shortly")
    if any(m.get("role") not in ("user","assistant") or not m.get("content") or len(m["content"])>(12000 if m["role"]=="assistant" else 2500) for m in request.messages): raise HTTPException(400,"Invalid conversation")
    _requests.append(now)
    return await asyncio.to_thread(groq_chat,request.messages)
