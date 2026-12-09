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
