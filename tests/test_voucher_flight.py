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
from flight_lookup import matches, lookup_flight, FlightLookupError, tavily_matches, free_allowance, dated_tracker_links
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

# Public source layouts are exercised with synthetic fixtures; no live key or charge.
source="https://www.flightstats.com/v2/flight-tracker/AI/2356?date=16&month=12&year=2026"
flightstats_text="""# Air India AI 2356 Flight Tracker
## Flight Status
AI 2356
Air India
BKK
Bangkok
DEL
Delhi
Scheduled
BKK
Bangkok, TH
Bangkok Airport
Flight Departure Times
16-Dec-2026
Scheduled
15:10 +07
Actual
15:45 +07
Terminal
N/A
Gate
N/A
DEL
Delhi, IN
Delhi Airport
Flight Arrival Times
16-Dec-2026
Scheduled
18:35 IST
Estimated
18:06 IST
Terminal
3
Gate
N/A
## Additional Details
"""
trip_source="https://www.trip.com/flights/status-ai2356/"
trip_text="""# AI2356 Flight Status
BKK-DEL
Scheduled
Bangkok(BKK)
15:45
Scheduled: 15:10, Dec 16
Airport
New Delhi(DEL)
18:06
Scheduled: 18:35, Dec 16
Airport
Check-in closes at 2026-12-16 14:10.
## Flight History
"""
def search_result(raw=flightstats_text,url=source):
    return {"results":[{"url":url,"raw_content":raw,"content":""}],"answer":"Untrusted generated answer: 99:99"}
web=tavily_matches(search_result(),"AI2356","2026-12-16","Arrival","DEL")
assert len(web)==1 and web[0]["time"]=="18:35" and web[0]["source_url"]==source
assert web[0]["departure"]["time"]=="15:10" and web[0]["arrival"]["terminal"]=="3"
assert tavily_matches(search_result(),"AI2356","2026-12-16","Departure","BKK")[0]["time"]=="15:10"
assert tavily_matches(search_result(),"AI2356","2026-12-17","Arrival")==[]
assert tavily_matches(search_result(),"AI2356","2026-12-16","Arrival","BKK")==[]
assert tavily_matches(search_result(),"AI2357","2026-12-16","Arrival")==[]
assert tavily_matches(search_result(flightstats_text,"https://example.com/v2/flight-tracker/AI/2356"),"AI2356","2026-12-16","Arrival")==[]
assert tavily_matches(search_result(flightstats_text.replace("18:35 IST","99:99 IST")),"AI2356","2026-12-16","Arrival")==[]
assert tavily_matches(search_result(flightstats_text.replace("Scheduled\nBKK","Cancelled\nBKK",1)),"AI2356","2026-12-17","Arrival")==[]
try:
    tavily_matches(search_result(flightstats_text.replace("Scheduled\nBKK","Cancelled\nBKK",1)),"AI2356","2026-12-16","Arrival")
    raise AssertionError("Cancelled flight must not autofill")
except FlightLookupError as exc: assert exc.status==409
assert tavily_matches(search_result(trip_text,trip_source),"AI2356","2026-12-16","Arrival")[0]["time"]=="18:35"
assert tavily_matches(search_result(trip_text.replace("Check-in closes at 2026-12-16 14:10.",""),trip_source),"AI2356","2026-12-16","Arrival")==[]
assert tavily_matches(search_result(flightstats_text.replace("16-Dec-2026","15-Dec-2026",1)),"AI2356","2026-12-16","Arrival")[0]["departure"]["date"]=="2026-12-15"
bad=search_result();bad["results"].append({"url":source,"raw_content":flightstats_text.replace("18:35 IST","19:35 IST")})
assert len(tavily_matches(bad,"AI2356","2026-12-16","Arrival"))==2
# Current FlightStats detail layout, with explicitly dated scheduled gate times.
tracker_link="https://www.flightstats.com/v2/flight-tracker/AI/2356"
tracker_payload={"results":[{"url":tracker_link,"raw_content":"[15:10 BKK DEL 18:35](/v2/flight-tracker/AI/2356?date=16&flightId=1425292011&month=12&year=2026)"}]}
links=dated_tracker_links(tracker_payload,"AI2356","2026-12-16","Arrival")
assert len(links)==2 and "flightId=1425292011" in links[0] and "date=15" in links[1]
assert not dated_tracker_links(tracker_payload,"AI2357","2026-12-16","Arrival")
detail_source="https://www.flightstats.com/v2/flight-details/AI/2356"
detail_text="""# (AI) Air India 2356 Flight Details
Scheduled
## Departure
## BKK
Bangkok Suvarnabhumi International Airport, TH
Flight Gate Times
16-Dec-2026
Scheduled
#### 15:10
Estimated
15:10
Flight Runway Times
## Arrival
## DEL
Delhi Indira Gandhi International Airport, IN
Flight Gate Times
16-Dec-2026
Scheduled
#### 18:35
Estimated
18:26
"""
detail_payload={"results":[{"url":detail_source,"raw_content":detail_text}]}
detail=tavily_matches(detail_payload,"AI2356","2026-12-16","Arrival","DEL")
assert len(detail)==1 and detail[0]["time"]=="18:35"
assert not tavily_matches(detail_payload,"AI2356","2026-12-17","Arrival","DEL")
assert not tavily_matches(detail_payload,"AI2356","2026-12-16","Arrival","BKK")
# Published schedule fallback: require exact listed departure date for Begins Now.
info_text="# IndiGo\n### IGO1305 / 6E1305\nICAO: IGO1305 IATA: 6E1305\n### Flight schedule\nDeparture\nArrive\nAircraft\nEffective\nAvalibility\n20:50\nBangkok (BKK)\n00:05\nDelhi (DEL) T3\nAirbus A321neo\nBegins\nNow\nValid to\n2027-03-27\nsun\nmon\ntue\nwed\nthu\nfri\nsat\nEvery weekday\nIndiGo\nIGO1305\nDuration\n4h 45m\nSame day flight\nNo\nTerminal\nArrival: T3\n### General route info\n### Upcoming scheduled flights in the coming 30 days\n25 Dec 2026\n20:50\nBangkok(BKK)\nDelhi(DEL)\nAirbus A321neo\n6E1305\n"
info_url="https://www.flight.info/6E1305"
info_payload=search_result(info_text,info_url)
info=tavily_matches(info_payload,"6E1305","2026-12-25","Departure","BKK")
assert len(info)==1 and info[0]["time"]=="20:50" and info[0]["arrival"]["date"]=="2026-12-26"
assert tavily_matches(info_payload,"6E1305","2026-12-26","Arrival","DEL")[0]["time"]=="00:05"
assert not tavily_matches(info_payload,"6E1305","2026-12-24","Departure","BKK")
assert not tavily_matches(info_payload,"6E1305","2026-12-25","Arrival","DEL")
assert not tavily_matches(search_result(info_text.replace("IATA: 6E1305","IATA: 6E999"),info_url),"6E1305","2026-12-25","Departure","BKK")
assert not tavily_matches(info_payload,"6E1305","2026-12-25","Departure","DMK")
# Trip.com current multi-card layout: one route heading, several dates.
multi_trip="""# AI2333 Flight Status (Bangkok to New Delhi)
BKK-DEL
Arrived
Bangkok(BKK)
07:31
Scheduled: 07:30, Dec 15
Suvarnabhumi Airport
New Delhi(DEL)
10:26
Scheduled: 10:45, Dec 15
Scheduled
Bangkok(BKK)
07:30
Scheduled: 07:30, Dec 16
Suvarnabhumi Airport
New Delhi(DEL)
10:26
Scheduled: 10:45, Dec 16
Check-in closes at 2026-12-16 06:30.
Scheduled
Bangkok(BKK)
07:30
Scheduled: 07:30, Dec 17
Suvarnabhumi Airport
New Delhi(DEL)
10:45
Scheduled: 10:45, Dec 17
Check-in closes at 2026-12-17 06:30.
"""
multi_payload=search_result(multi_trip,"https://ae.trip.com/flights/status-ai2333/")
assert tavily_matches(multi_payload,"AI2333","2026-12-16","Arrival")[0]["airport"]=="DEL"
assert tavily_matches(multi_payload,"AI2333","2026-12-17","Departure")[0]["time"]=="07:30"
assert not tavily_matches(multi_payload,"AI2333","2026-12-15","Arrival")
# Published schedule in a labelled or markdown table is equivalent to the expanded rows.
table_info=info_text.replace("25 Dec 2026\n20:50\nBangkok(BKK)\nDelhi(DEL)\nAirbus A321neo\n6E1305","| Date | Time | From | To | Aircraft | Status |\n| 25 Dec 2026 | 20:50 | Bangkok(BKK) | Delhi(DEL) | Airbus A321neo | 6E1305 |")
assert tavily_matches(search_result(table_info,info_url),"6E1305","2026-12-26","Arrival")[0]["time"]=="00:05"
label_info=info_text.replace("25 Dec 2026\n20:50\nBangkok(BKK)\nDelhi(DEL)\nAirbus A321neo\n6E1305","Date:\n25 Dec 2026\nTime:\n20:50\nFrom:\nBangkok(BKK)\nTo:\nDelhi(DEL)\nAircraft:\nAirbus A321neo\nStatus:\n6E1305")
assert tavily_matches(search_result(label_info,info_url),"6E1305","2026-12-26","Arrival")[0]["time"]=="00:05"
free={"account":{"current_plan":"Researcher","plan_usage":10,"plan_limit":1000,"paygo_usage":0,"paygo_limit":0},"key":{"usage":10,"limit":1000}}
assert free_allowance(free)
null_free=deepcopy(free);null_free["account"]["paygo_limit"]=None;assert free_allowance(null_free)
missing=deepcopy(free);del missing["account"]["paygo_limit"];assert not free_allowance(missing)
for changes in ({"current_plan":"Bootstrap"},{"paygo_limit":100},{"plan_usage":1000},{"plan_usage":991},{"paygo_usage":1}):
    modified=deepcopy(free);modified["account"].update(changes);assert not free_allowance(modified)
class WebResponse:
    status_code=200
    def __init__(self,json): self.data=json
    def raise_for_status(self): pass
    def json(self): return self.data
class WebClient:
    def __init__(self,usage=free): self.usage=usage;self.posts=0
    async def __aenter__(self): return self
    async def __aexit__(self,*args): pass
    async def get(self,url,headers):
        assert url==flight_lookup.TAVILY_URL+"/usage" and headers["Authorization"]=="Bearer test-only"
        return WebResponse(self.usage)
    async def post(self,url,headers,json):
        self.posts+=1
        assert url==flight_lookup.TAVILY_URL+"/search"
        assert headers["Authorization"]=="Bearer test-only"
        assert json["search_depth"]=="basic" and json["auto_parameters"] is False and json["include_answer"] is False
        assert "AI2356" in json["query"] and "2026-12-16" in json["query"] and "2026-12-15" in json["query"]
        return WebResponse(search_result())
with patch.dict(os.environ,{"TAVILY_API_KEY":"test-only","GROQ_API_KEY":"must-not-be-used"}),patch.object(flight_lookup.httpx,"AsyncClient",return_value=WebClient()) as upstream:
    assert asyncio.run(lookup_flight("AI 2356","2026-12-16","Arrival","DEL"))[0]["time"]=="18:35"
    assert asyncio.run(lookup_flight("AI2356","2026-12-16","Arrival","DEL"))[0]["time"]=="18:35"
    assert upstream.call_count==1 # cache avoids duplicate calls
# When search returns only the wrong date, the bounded extraction fallback can
# recover a date-specific published schedule, without relaxing the quota guard.
class TimetableClient(WebClient):
    async def post(self,url,headers,json):
        self.posts+=1
        if url.endswith("/search"):
            return WebResponse({"results":[]})
        assert url.endswith("/extract") and json["urls"][0]=="https://www.flight.info/6E1305"
        return WebResponse(info_payload)
tt=TimetableClient()
with patch.dict(os.environ,{"TAVILY_API_KEY":"test-only"}),patch.object(flight_lookup.httpx,"AsyncClient",return_value=tt):
    result=asyncio.run(lookup_flight("6E1305","2026-12-25","Departure","BKK"))
    assert result[0]["time"]=="20:50" and tt.posts==2
# Undated lookup uses a current published schedule and flags it as a reference.
class FixedDateTime(flight_lookup.datetime):
    @classmethod
    def now(cls,tz=None):
        return cls(2026,12,16,10,0,tzinfo=tz)
class UndatedClient(WebClient):
    async def post(self,url,headers,json):
        self.posts+=1
        assert url.endswith("/search") and "AI2333" in json["query"]
        return WebResponse(multi_payload)
with patch.dict(os.environ,{"TAVILY_API_KEY":"test-only"}),patch.object(flight_lookup,"datetime",FixedDateTime),patch.object(flight_lookup.httpx,"AsyncClient",return_value=UndatedClient()):
    ref=asyncio.run(lookup_flight("AI 2333","","Arrival","",True))[0]
    assert ref["airport"]=="DEL" and ref["time"]=="10:45" and ref["schedule_only"] is True
flight_lookup._web_calls.clear()  # isolate provider quota regression from earlier success cases
paid=deepcopy(free);paid["account"]["paygo_limit"]=50
paid_client=WebClient(paid)
with patch.dict(os.environ,{"TAVILY_API_KEY":"test-only"}),patch.object(flight_lookup.httpx,"AsyncClient",return_value=paid_client):
    try:
        asyncio.run(lookup_flight("AI2356","2026-12-17","Arrival","DEL"))
        raise AssertionError("Paid account must reject before search")
    except FlightLookupError as exc: assert exc.status==503 and paid_client.posts==0

os.environ["VOUCHER_STUDIO_PASSWORD"]="test-only-staff-password"
os.environ.pop("AERODATABOX_API_KEY",None)
os.environ.pop("TAVILY_API_KEY",None)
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
assert TestClient(app,base_url="https://testserver").post("/studio/normalize-itinerary",json={"text":"Coral Island","days":5},headers=origin).status_code==401
assert c.post("/studio/normalize-itinerary",json={"text":"Coral Island","days":5}).status_code==403
assert c.post("/studio/normalize-itinerary",json={"text":"","days":5},headers=origin).status_code==400
# Only admin can persist a reusable pickup; malformed records and cross-origin writes fail.
sample_default={"destination":"Thailand","city":"Bangkok","activity":"Jurassic World Experience PVT","time":"11:45"}
assert c.post("/studio/pickup-defaults",json={"items":[sample_default]},headers=origin).status_code==403
admin=TestClient(app,base_url="https://testserver")
os.environ["VOUCHER_ADMIN_PASSWORD"]="test-admin-secret-only"
assert admin.post("/studio/login",data={"role":"admin","username":"Admin","password":os.environ["VOUCHER_ADMIN_PASSWORD"]},headers=origin,follow_redirects=False).status_code==303
assert 'data-pickup-admin="true"' in admin.get("/studio").text
assert admin.post("/studio/pickup-defaults",json={"items":[sample_default]}).status_code==403
with patch("app.PickupStore") as store:
    store.return_value.save=AsyncMock()
    store.return_value.list=AsyncMock(return_value=[sample_default])
    assert admin.post("/studio/pickup-defaults",json={"items":[sample_default]},headers=origin).json()=={"saved":1}
    store.return_value.save.assert_awaited_once_with([sample_default])
    assert admin.post("/studio/pickup-defaults",json={"items":[dict(sample_default,time="99:00")]},headers=origin).status_code==400
    assert c.get("/studio/pickup-defaults").json()=={"items":[sample_default]}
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
    for name,value in {"guest":"Sample Guest","destination":"Thailand","pax":"2 Adults","reference":"TEST-01","arrival":"2027-01-02","departure":"2027-01-05","flight0":"6E123","flight1":"BKK"}.items(): fill(name,value)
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
    fill("flight3","6E456"); fill("flight4","BKK"); fill("flight5","14:00")
    fill("itinerary","Coral Island\nAlcazar")
    page.locator("#smart-arrange").click()
    draft=page.locator("[name=itinerary]").input_value()
    assert any("Coral Island" in line and "Alcazar" in line for line in draft.splitlines()),draft
    assert "Suggested pickup: 08:30 local" in draft,draft
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert "08:30 local" in page.locator("#voucher").inner_text()
    assert "AeroDataBox" not in page.locator("#voucher").inner_text()
    assert page.locator("[name=arrivalTransferMinutes], [name=departureTransferMinutes]").count()==0
    assert "transfer duration" not in page.locator("#voucher").inner_text().lower()
    assert page.evaluate("routeEstimate(\'BKK\', [\'Sample Hotel\', \'\', \'\', \'\', \'\', \'Pattaya\'])") == 150
    assert page.evaluate("routeEstimate(\'XXX\', [\'Sample Hotel\', \'\', \'\', \'\', \'\', \'Pattaya\'])") is None
    assert page.pdf(format="A4").startswith(b"%PDF")
    assert not errors,errors
    # Airport name instead of IATA must not cause an invalid request.
    page.unroute("https://testserver/studio/flight-lookup")
    test_calls=[]
    def airport_name_response(route):
        body=route.request.post_data_json
        test_calls.append(body)
        route.fulfill(json={"options":matches(payload,"6E123",body["date"],body["role"],"BKK")})
    page.route("https://testserver/studio/flight-lookup",airport_name_response)
    fill("flight2","")
    fill("flight1","Bangkok")
    page.locator("#lookup-Arrival").click()
    page.wait_for_function("document.querySelector('[name=flight2]').value==='10:30'")
    assert test_calls[-1]["airport"]==""
    assert page.locator('[name="flight1"]').input_value()=="BKK"
    page.unroute("https://testserver/studio/flight-lookup")
    # Browser receives sourced web result and fills it without requiring external navigation.
    calls=[]
    def respond_web(route):
        calls.append(route.request.post_data_json)
        route.fulfill(json={"options":web})
    page.route("https://testserver/studio/flight-lookup",respond_web)
    fill("arrival","2026-12-16");fill("flight0","AI2356")
    # Input alone triggers a debounced search without leaving the flight field.
    assert page.locator('[name="flight0"]').evaluate('(el)=>el===document.activeElement')
    page.wait_for_function("document.querySelector('[name=flight2]').value==='18:35'")
    assert calls==[{"number":"AI2356","date":"2026-12-16","role":"Arrival","airport":"","allow_schedule":True}],calls
    assert page.locator('[name="flight1"]').input_value()=="DEL"
    page.locator('[name="flight0"]').focus()
    page.locator('[name="guest"]').focus()
    assert len(calls)==1
    assert "Tavily web search" in page.locator("#lookup-Arrival-status").inner_text()
    assert "BKK 15:10" in page.locator("#lookup-Arrival-status").inner_text()
    assert page.locator("#lookup-Arrival-status a").get_attribute("href")==source
    # Flight-number-only entry must autofill a clearly labelled reference schedule.
    page.unroute("https://testserver/studio/flight-lookup")
    undated_calls=[]
    reference=dict(tavily_matches(multi_payload,"AI2333","2026-12-16","Arrival")[0],schedule_only=True)
    def undated_response(route):
        undated_calls.append(route.request.post_data_json)
        route.fulfill(json={"options":[reference]})
    page.route("https://testserver/studio/flight-lookup",undated_response)
    fill("arrival","");fill("flight0","AI 2333")
    page.wait_for_function("document.querySelector('[name=flight2]').value==='10:45'")
    assert undated_calls[-1]["date"]=="" and undated_calls[-1]["allow_schedule"]
    assert page.locator('[name="flight1"]').input_value()=="DEL"
    assert "travel date not verified" in page.locator("#lookup-Arrival-status").inner_text()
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
    # Multiple explicitly numbered services on the same day must generate a single day section.
    fill("departure","2027-01-06")
    page.locator("#hotels input").nth(2).fill("2027-01-06")
    repeated="""Day 1. Arrival at Bangkok Airport & Transfer to Pattaya Hotel by PVT basis
Day 1. Alcazar Show by PVT basis Pick Up Time - 06:00 PM
Day 2. Coral Island Tour with Lunch by SIC basis Pick Up Time - 09:00 AM
Day 3. Nong Nooch Village Tour with Lunch
Day 4. Pattaya City Tour with Tiger Park (Medium Tiger) by PVT basis Pick Up Time - 11:00 AM
Day 5. Checkout from Pattaya Hotel & Transfer to Bangkok Airport by PVT basis Pick Up Time - 03:00 AM"""
    fill("itinerary",repeated)
    page.locator("#smart-arrange").click()
    assert page.locator("[name=itinerary]").input_value()==repeated
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert page.locator("#voucher h4").count()==5
    day1=page.locator("#voucher h4").first.locator("xpath=following-sibling::table[1]")
    assert day1.locator("tbody tr").count()==2
    assert day1.locator("tbody tr").nth(1).locator("td").first.inner_text()=="06:00 PM"
    assert "Arrival at Bangkok Airport" in day1.inner_text()
    assert "Alcazar Show" in day1.inner_text()
    assert page.locator("#voucher h4").last.locator("xpath=following-sibling::table[1]").locator("tbody tr td").first.inner_text()=="03:00 AM"
    assert page.pdf(format="A4").startswith(b"%PDF")
    fill("itinerary",repeated.replace("Day 3. Nong Nooch Village Tour with Lunch\n",""))
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert "No service specified" in page.locator("#voucher").inner_text()
    assert "confirm itinerary" not in page.locator("#voucher").inner_text()
    fill("itinerary",repeated.replace("Day 1. Alcazar","Alcazar"))
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert page.locator("#voucher h4").count()==5
    assert not errors,errors
    # Mixed day labels and inline headings, without changing the supplied services.
    fill("itinerary",repeated.replace("Day 1.","D1 -").replace("Day 2.","Second day:").replace("Day 3.","Day Three:").replace("\nDay 4."," Day 4."))
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert page.locator("#voucher h4").count()==5
    assert "06:00 PM" in page.locator("#voucher").inner_text()
    # Direct preview from plain activities.
    fill("itinerary","Coral Island, Alcazar")
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert "Coral Island" in page.locator("#voucher").inner_text()
    # Unknown pickup times request staff confirmation instead of printing blanks.
    page.route("https://testserver/studio/pickup-defaults",lambda route:route.fulfill(json={"items":[]}))
    fill("itinerary","Jurassic World Experience PVT")
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#pickup-review").is_visible()
    assert not page.locator("#voucher").is_visible()
    assert page.locator("#pickup-questions input[type=time]").count()==1
    page.locator("#pickup-apply").click()
    assert "Please enter every pickup" in page.locator("#pickup-status").inner_text()
    page.locator("#pickup-questions input[type=time]").fill("11:45")
    page.locator("#pickup-apply").click()
    page.locator("#voucher").wait_for(state="visible")
    assert "Jurassic World Experience PVT" in page.locator("#voucher").inner_text()
    assert "11:45 AM" in page.locator("#voucher").inner_text()
    assert not page.locator("#pickup-review").is_visible()
    assert "11:45 AM" in page.locator("[name=itinerary]").input_value()
    # Explicit pickup time is retained; multiple new activities are independent.
    fill("itinerary","Day 1 Arrival\nDay 2 Jurassic World Experience PVT Pick Up Time - 10:15 AM; New Aquarium\nDay 3 New Aquarium\nDay 4 Leisure\nDay 5 Departure")
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#pickup-questions input[type=time]").count()==2
    page.locator("#pickup-questions input[type=time]").nth(0).fill("13:30")
    page.locator("#pickup-questions input[type=checkbox]").nth(2).check()
    page.locator("#pickup-apply").click()
    page.locator("#voucher").wait_for(state="visible")
    assert "10:15 AM" in page.locator("#voucher").inner_text()
    assert "01:30 PM" in page.locator("#voucher").inner_text()
    assert "No pickup required" not in page.locator("#voucher").inner_text()
    page.unroute("https://testserver/studio/pickup-defaults")
    # Narrative is normalized by the AI endpoint before preview.
    prose="We arrive at Bangkok Airport and transfer to Pattaya Hotel by PVT, then Alcazar Show PVT pickup 06:00 PM. Next day Coral Island Tour with Lunch SIC pickup 09:00 AM. Day three Nong Nooch Village Tour with Lunch. Day four Pattaya City Tour and Tiger Park (Medium Tiger) PVT pickup 11:00 AM. Day five checkout and transfer to Bangkok Airport PVT pickup 03:00 AM."
    def normalize(route):
        assert route.request.post_data_json=={"text":prose,"days":5}
        route.fulfill(json={"lines":repeated.splitlines()})
    page.route("https://testserver/studio/normalize-itinerary",normalize)
    fill("itinerary",prose)
    page.get_by_role("button",name="Generate voucher preview").click()
    page.locator("#voucher").wait_for(state="visible")
    assert "06:00 PM" in page.locator("#voucher").inner_text()
    page.unroute("https://testserver/studio/normalize-itinerary")
    page.route("https://testserver/studio/normalize-itinerary",lambda route:route.fulfill(status=503,json={"error":"AI unavailable"}))
    fill("itinerary",prose)
    page.get_by_role("button",name="Generate voucher preview").click()
    page.wait_for_function("document.querySelector('#error').textContent.includes('AI unavailable')")
    assert page.locator("[name=itinerary]").input_value()==prose
    assert not errors,errors
    # Full booking-message import: exact dates, hotels, self-booked status, pax, timings and mismatched services.
    page.on("dialog",lambda dialog:dialog.accept())
    page.locator("#booking-paste").fill("Kindly Confirm this Booking As Per below details :-\nDestination - Thailand\nHotel - Grande Centre Point Pattaya (Book by own)\nCheck in - 20 Dec 2026\nCheck out - 22 Dec 2026\n\nAvani Sukhumvit Bangkok (Book by own)\nCheck in - 22 Dec 2026\nCheck out - 25 Dec 2026\nRoom - 4\nAdult - 8\nInclusions :-\nNong Nooch Village Tour with Lunch by PVT basis\nUnder Water World by PVT basis\nCoral island Tour with Lunch by SIC basis\nSafari World & Marine Park With Lunch PVT basis\nChao Phraya Dinner Cruise by PVT basis\nBangkok Airport To Pattaya Hotel To Bangkok Hotel To Bangkok Airport Transfer by PVT basis\n\nKindly Make Day Wise itinerary As Per below details :-\nDay 1: Arrival in Bangkok – Transfer to Pattaya Upon arrival at Bangkok International Airport, meet our local representative/driver who will assist you with your transfer to Pattaya. Upon arrival, check in to your hotel and relax after your journey.\nDay 2: Coral Island Tour with Lunch & Underwater World Pattaya After breakfast, proceed for Coral Island. - 09:30 AM: Pickup from the hotel and transfer to the pier. - 03:30 PM: Return to your hotel. Later, at 04:00 PM, get ready for another exciting experience with a visit to Underwater World Pattaya. - 07:00 PM: Return transfer to the hotel.\nDay 3: Pattaya – Nong Nooch Tropical Garden – Transfer to Bangkok After breakfast, check out from your Pattaya hotel. - 10:00 AM: Pickup from the Pattaya hotel. After completing the sightseeing tour, proceed towards Bangkok. - 05:00 PM: Arrival at your Bangkok hotel.\nDay 4: Bangkok – Full Day Safari World & Marine Park with Lunch (Private Basis)\nDay 5: Bangkok – Mahanakhon SkyWalk Experience At around 11:00 AM, proceed for an exciting visit to the King Power Mahanakhon SkyWalk. - 11:00 AM: Pickup from the hotel. After spending a wonderful time at the SkyWalk, return to the hotel by approximately 02:00 PM.\nDay 6: Departure from Bangkok After breakfast, check out from the hotel. Our driver will pick you up for your transfer to Bangkok International Airport according to your flight schedule.")
    page.locator("#booking-import").click()
    assert page.locator('[name="destination"]').input_value()=="Thailand"
    assert page.locator('[name="pax"]').input_value()=="8 Adults"
    assert page.locator('[name="arrival"]').input_value()=="2026-12-20"
    assert page.locator('[name="departure"]').input_value()=="2026-12-25"
    assert page.locator('#hotels input').nth(0).input_value()=="Grande Centre Point Pattaya (Book by own)"
    assert page.locator('#hotels input').nth(6).input_value()=="Avani Sukhumvit Bangkok (Book by own)"
    assert page.locator('#hotels input').nth(3).input_value().startswith("4 room(s)")
    assert page.locator('[name="guest"]').input_value()==""
    assert page.locator('[name="reference"]').input_value()==""
    assert page.locator('[name="flight0"]').input_value()==""
    assert "Chao Phraya Dinner Cruise is listed" in page.locator("#booking-import-status").inner_text()
    assert "Mahanakhon SkyWalk is scheduled" in page.locator("#booking-import-status").inner_text()
    fill("guest","Sample Guest")
    fill("reference","TEST-IMPORT")
    page.get_by_role("button",name="Generate voucher preview").click()
    assert page.locator("#voucher").is_visible()
    assert page.locator("#voucher h4").count()==6
    page.locator("#download-pdf").click()
    assert "checkbox" in page.locator("#export-status").inner_text()
    page.locator("#import-confirm").check()
    assert page.locator("#voucher").is_visible()
    assert page.locator("#export-confirm").is_checked()
    with page.expect_download() as saved:
        page.locator("#download-pdf").click()
    assert saved.value.path().read_bytes().startswith(b"%PDF-")
    assert saved.value.suggested_filename=="Voucher-TEST-IMPORT.pdf"
    for phrase in ["09:30 AM","04:00 PM","10:00 AM","11:00 AM","Book by own","8 Adults","Mahanakhon SkyWalk"]:
        assert phrase in page.locator("#voucher").inner_text(),phrase
    guest_text=page.locator("#voucher").inner_text()
    for internal in ["Return:","03:30 PM","07:00 PM","05:00 PM","02:00 PM","confirm with supplier","inclusion to confirm","as supplied","To confirm:"]:
        assert internal.lower() not in guest_text.lower(),internal
    widths=page.locator('#voucher table[data-kind=land] th:first-child').evaluate_all("(xs)=>xs.map(x=>x.getBoundingClientRect().width)")
    assert max(widths)-min(widths)<1,widths
    assert "20 Dec 26" in guest_text and "25 Dec 26" in guest_text
    # Verify the complete voucher, including flight details, without a footer-only page.
    fill("flight0","6E1347");fill("flight1","BKK");fill("flight2","12:05")
    fill("flight3","6E1305");fill("flight4","BKK");fill("flight5","20:50")
    page.get_by_role("button",name="Generate voucher preview").click()
    assert "6E1347" in page.locator("#voucher").inner_text()
    assert "6E1305" in page.locator("#voucher").inner_text()
    assert page.pdf(path="voucher-layout-qa.pdf",format="A4",print_background=True).startswith(b"%PDF")
    assert not errors,errors
    browser.close()
print("Flight exact date, sector, duplicate, cancellation, auth, no-key, UI stale-value, ambiguity, failure, manual fallback, combined activities and pickup/PDF checks passed")



