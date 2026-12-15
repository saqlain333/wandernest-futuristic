"""Flight lookup regressions: mocked provider, real browser and staff API."""
import os
import sys
import asyncio
from pathlib import Path
from unittest.mock import patch, AsyncMock
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"travel-ai"))
from app import app
from flight_lookup import matches, lookup_flight, FlightLookupError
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
    page.route("https://testserver/studio/flight-lookup",lambda route:route.fulfill(status=503,json={"error":"Provider unavailable; use ticket details."}))
    fill("flight0","6E999")
    assert page.locator("[name=itinerary]").input_value()=="Coral Island\nAlcazar"
    page.locator("#lookup-Arrival").click()
    page.wait_for_function("document.querySelector('#lookup-Arrival-status').textContent.includes('Provider unavailable')")
    assert page.locator("[name=flight2]").input_value()==""
    fill("flight2","12:00")
    assert page.locator("[name=flight2]").input_value()=="12:00"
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
