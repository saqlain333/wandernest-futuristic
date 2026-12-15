"""Flight lookup regressions: mocked provider, real browser and staff API."""
import os
import sys
import asyncio
import json
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"travel-ai"))
from app import app
from flight_lookup import matches, lookup_flight, FlightLookupError, web_matches
import flight_lookup

def flight(number="6E123", date="2027-01-02", time="10:30", code="BKK", status="Scheduled"):
    return {"number":number,"status":status,"arrival":{"airport":{"iata":code},"scheduledTime":{"local":date+" "+time+"+07:00"}},"departure":{"airport":{"iata":"DEL"},"scheduledTime":{"local":"2027-01-01 23:20+05:30"}}}

payload = [flight(),flight(),flight(date="2027-01-01"),flight(code="DMK"),flight(number="6E456"),flight(status="Canceled")]
assert matches(payload,"6E123","2027-01-02","Arrival","BKK")==[{"number":"6E123","date":"2027-01-02","airport":"BKK","time":"10:30","other_airport":"DEL","source":"AeroDataBox"}]
assert len(matches(payload,"6E123","2027-01-02","Arrival"))==2
assert matches(payload,"6E123","2027-01-02","Departure")==[]
assert matches(payload,"6E123","2027-01-01","Departure","DEL")[0]["time"]=="23:20"
assert matches(payload,"6E123","2027-01-03","Arrival")==[]
# Mock the provider HTTP client; check correct exact-date request and output.
class FakeResponse:
    status_code=200
    def raise_for_status(self): pass
    def json(self): return payload
class FakeClient:
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def get(self,url,headers,params):
        assert url.endswith("/flights/number/6E123/2027-01-02")
        assert headers["X-RapidAPI-Key"]=="test-only"
        assert params["dateLocalRole"]=="Arrival"
        return FakeResponse()
with patch.dict(os.environ,{"AERODATABOX_API_KEY":"test-only","AERODATABOX_COMMERCIAL_ALLOWED":"yes"}), patch.object(flight_lookup.httpx,"AsyncClient",return_value=FakeClient()):
    assert asyncio.run(lookup_flight("6E 123","2027-01-02","Arrival","BKK"))[0]["time"]=="10:30"

# AI2356 regression fixture models a cited search response; no live charge or key needed.
source="https://www.flightradar24.com/data/flights/ai2356/schedules/5900281104"
row={"number":"AI2356","airline":"Air India","departure":{"airport":"BKK","date":"2026-12-16","time":"15:10","terminal":""},"arrival":{"airport":"DEL","date":"2026-12-16","time":"18:35","terminal":""},"status":"scheduled","source_url":source}
def answer(rows, cite=True):
    return {"content":json.dumps({"flights":rows}),"annotations":[{"type":"url_citation","url_citation":{"url":source,"title":"AI2356 dated schedule"}}] if cite else []}
message=answer([row])
web=web_matches(message,"AI2356","2026-12-16","Arrival","DEL")
assert len(web)==1 and web[0]["time"]=="18:35" and web[0]["source_url"]==source
assert web_matches(message,"AI2356","2026-12-16","Departure","BKK")[0]["time"]=="15:10"
assert web_matches(message,"AI2356","2026-12-17","Arrival","DEL")==[]
assert web_matches(message,"AI2356","2026-12-16","Arrival","BKK")==[]
assert web_matches(message,"AI2357","2026-12-16","Arrival")==[]
assert web_matches(answer([row],False),"AI2356","2026-12-16","Arrival")==[]
bad=deepcopy(row);bad["source_url"]="https://example.com/made-up"
assert web_matches(answer([bad]),"AI2356","2026-12-16","Arrival")==[]
bad=deepcopy(row);bad["arrival"]["time"]="6:35 PM"
assert web_matches(answer([bad]),"AI2356","2026-12-16","Arrival")==[]
bad=deepcopy(row);bad["status"]="cancelled"
try:
    web_matches(answer([bad]),"AI2356","2026-12-16","Arrival")
    raise AssertionError("Cancelled flight must not autofill")
except FlightLookupError as exc: assert exc.status==409
overnight=deepcopy(row);overnight["departure"]["date"]="2026-12-15"
assert web_matches(answer([overnight]),"AI2356","2026-12-16","Arrival")[0]["departure"]["date"]=="2026-12-15"
class WebResponse:
    status_code=200
    def raise_for_status(self): pass
    def json(self): return {"choices":[{"message":message}]}
class WebClient:
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def post(self,url,headers,json):
        assert url==flight_lookup.GROQ_SEARCH_URL
        assert headers["Authorization"]=="Bearer test-only"
        assert json["tools"]==[{"type":"browser_search"}] and json["tool_choice"]=="required"
        assert "AI2356" in json["messages"][0]["content"] and "2026-12-16" in json["messages"][0]["content"]
        assert "response_format" not in json
        return WebResponse()
with patch.dict(os.environ,{"GROQ_API_KEY":"test-only","GROQ_FLIGHT_SEARCH_FREE_CONFIRMED":"yes"}),patch.object(flight_lookup.httpx,"AsyncClient",return_value=WebClient()) as upstream:
    assert asyncio.run(lookup_flight("AI 2356","2026-12-16","Arrival","DEL"))[0]["time"]=="18:35"
    assert asyncio.run(lookup_flight("AI2356","2026-12-16","Arrival","DEL"))[0]["time"]=="18:35"
    assert upstream.call_count==1 # cached, no duplicate request

os.environ["VOUCHER_STUDIO_PASSWORD"]="test-only-staff-password"
os.environ.pop("AERODATABOX_API_KEY",None)
c=TestClient(app,base_url="https://testserver")
params={"number":"6E123","date":"2027-01-02","role":"Arrival"}
auth=("staff",os.environ["VOUCHER_STUDIO_PASSWORD"])
origin={"origin":"https://testserver"}
assert c.post("/studio/flight-lookup",json=params,headers=origin).status_code==401
assert c.post("/studio/flight-lookup",json=params,auth=auth).status_code==403
assert c.post("/studio/flight-lookup",json=params,auth=auth,headers=origin).status_code==503
with patch("app.lookup_flight",new=AsyncMock(return_value=matches(payload,"6E123","2027-01-02","Arrival","BKK"))):
    assert c.post("/studio/flight-lookup",json=params,auth=auth,headers=origin).json()["options"][0]["time"]=="10:30"
    assert c.post("/studio/login",data={"role":"staff","username":"staff","password":auth[1]},headers=origin,follow_redirects=False).status_code==303
    assert c.post("/studio/flight-lookup",json=params,headers=origin).status_code==200
html=c.get("/studio").text

with sync_playwright() as p:
    launch={"executable_path":os.environ["TEST_CHROMIUM"]} if os.getenv("TEST_CHROMIUM") else {}
    browser=p.chromium.launch(**launch)
    page=browser.new_page()
    errors=[]
    page.on("pageerror",lambda error: errors.append(str(error)))
    page.route("https://testserver/studio",lambda route:route.fulfill(body=html,content_type="text/html"))
    def respond(route):
        body=route.request.post_data_json
        options=matches(payload,"6E123",body["date"],body["role"],body["airport"])
        route.fulfill(json={"options":options})
    page.route("https://testserver/studio/flight-lookup",respond)
    page.goto("https://testserver/studio")
    def fill(name,value): page.locator('[name="'+name+'"]').fill(value)
    for name,value in {"guest":"Sample Guest","destination":"Thailand","pax":"2 Adults","reference":"TEST-01","arrival":"2027-01-02","departure":"2027-01-05","flight0":"6E123","flight1":"BKK","arrivalTransferMinutes":"120"}.items(): fill(name,value)
    page.locator("#lookup-Arrival").click()
    page.wait_for_function("document.querySelector('[name=flight2]').value==='10:30'")
    assert "AeroDataBox" in page.locator("#lookup-Arrival-status").inner_text()
    fill("arrival","2027-01-03")
    assert page.locator("[name=flight2]").input_value()==""
    assert page.locator("[name=flight1]").input_value()==""
    fill("arrival","2027-01-02")
    page.locator("#lookup-Arrival").click()
    page.locator("#lookup-Arrival-options button").first.wait_for()
    assert page.locator("#lookup-Arrival-options button").count()==2
    page.locator("#lookup-Arrival-options button").first.click()
    assert page.locator("[name=flight2]").input_value()=="10:30"
    for i,value in enumerate(["Sample Pattaya Hotel","2027-01-02","2027-01-05","Deluxe","Breakfast","Pattaya"]):
        page.locator("#hotels input").nth(i).fill(value)
    fill("flight3","6E456"); fill("flight4","BKK"); fill("flight5","14:00"); fill("departureTransferMinutes","120")
    fill("itinerary","Coral Island\nAlcazar")
    page.locator("#smart-arrange").click()
    draft=page.locator("[name=itinerary]").input_value()
    assert any("Coral Island" in line and "Alcazar" in line for line in draft.splitlines()),draft
    assert "Suggested pickup: 09:00 local" in draft,draft
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert "09:00 local" in page.locator("#voucher").inner_text()
    assert "AeroDataBox" not in page.locator("#voucher").inner_text()
    assert page.pdf(format="A4").startswith(b"%PDF")
    assert not errors,errors
    page.unroute("https://testserver/studio/flight-lookup")
    # Browser receives sourced Groq result and fills it without requiring external navigation.
    calls=[]
    def respond_web(route):
        calls.append(route.request.post_data_json)
        route.fulfill(json={"options":web})
    page.route("https://testserver/studio/flight-lookup",respond_web)
    fill("arrival","2026-12-16");fill("flight0","AI2356")
    # Leaving the flight number field automatically uses the voucher date.
    page.locator('[name="guest"]').focus()
    page.wait_for_function("document.querySelector('[name=flight2]').value==='18:35'")
    assert calls==[{"number":"AI2356","date":"2026-12-16","role":"Arrival","airport":""}],calls
    assert page.locator('[name="flight1"]').input_value()=="DEL"
    page.locator('[name="flight0"]').focus()
    page.locator('[name="guest"]').focus()
    assert len(calls)==1
    assert "Groq web search" in page.locator("#lookup-Arrival-status").inner_text()
    assert "BKK 15:10" in page.locator("#lookup-Arrival-status").inner_text()
    assert page.locator("#lookup-Arrival-status a").get_attribute("href")==source
    fill("arrival","2027-01-02")
    page.unroute("https://testserver/studio/flight-lookup")
    page.route("https://testserver/studio/flight-lookup",lambda route:route.fulfill(status=503,json={"error":"Provider unavailable; use ticket details."}))
    fill("flight0","6E999")
    assert page.locator("[name=itinerary]").input_value()=="Coral Island\nAlcazar"
    page.locator("#lookup-Arrival").click()
    page.wait_for_function("document.querySelector('#lookup-Arrival-status').textContent.includes('Provider unavailable')")
    assert page.locator("[name=flight2]").input_value()==""
    fill("flight2","12:00")
    assert page.locator("[name=flight2]").input_value()=="12:00"
    page.locator("details").filter(has=page.locator("#ticket-paste")).locator("summary").click()
    page.locator("#ticket-paste").fill("Arrival: 6E123 BKK 2027-01-02 10:30\nDeparture: 6E456 BKK 2027-01-05 14:00")
    page.locator("#ticket-import").click()
    assert page.locator("[name=flight0]").input_value()=="6E123"
    assert page.locator("[name=flight2]").input_value()=="10:30"
    assert page.locator("[name=flight5]").input_value()=="14:00"
    page.locator("#ticket-paste").fill("Arrival: 6E123 BKK 2027-01-01 15:30")
    page.locator("#ticket-import").click()
    assert page.locator("[name=flight2]").input_value()=="10:30"
    browser.close()
print("Flight exact date, sector, duplicate, cancellation, auth, no-key, UI stale-value, ambiguity, failure, manual fallback, combined activities and pickup/PDF checks passed")


