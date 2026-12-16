"""Date-specific staff flight schedule lookup. No guest data leaves the studio."""
import os
import re
from urllib.parse import urlsplit, urljoin, parse_qs, urlencode
from datetime import date, datetime, timezone, timedelta
from collections import deque
from threading import Lock
from time import monotonic
import httpx

HOST = "aerodatabox.p.rapidapi.com"
SOURCE = "AeroDataBox"
_lock = Lock()
_calls = deque()
_cache = {}
_web_calls = deque()
_web_cache = {}

class FlightLookupError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status

def normalize_number(value):
    return re.sub(r"[\s-]+", "", value).upper()

def matches(payload, number, day, role, airport=""):
    """Only allow exact flight, local travel date, sector, scheduled time and airport."""
    if not isinstance(payload, list):
        raise FlightLookupError(502, "Unexpected flight data. Enter ticket details manually.")
    results = {}
    for flight in payload:
        if not isinstance(flight, dict) or normalize_number(str(flight.get("number", ""))) != number:
            continue
        if str(flight.get("status", "")).lower() in {"canceled", "cancelled", "diverted"}:
            continue
        sector = flight.get(role.lower()) or {}
        opposite = flight.get("departure" if role == "Arrival" else "arrival") or {}
        if not isinstance(sector, dict) or not isinstance(opposite, dict):
            continue
        airport_data = sector.get("airport") or {}
        other_data = opposite.get("airport") or {}
        scheduled = sector.get("scheduledTime") or {}
        if not all(isinstance(x, dict) for x in (airport_data, other_data, scheduled)):
            continue
        local = str(scheduled.get("local", ""))
        m = re.fullmatch(r"(\d{4}-\d{2}-\d{2})[ T]([01]\d|2[0-3]):([0-5]\d)(?::[0-5]\d)?(?:Z|\s*[+-]\d\d:\d\d)?", local)
        code = str(airport_data.get("iata", "")).upper()
        if not m or m[1] != day or not re.fullmatch(r"[A-Z]{3}", code) or (airport and airport != code):
            continue
        item = {"number": number, "date": day, "airport": code,
                "time": m[2]+":"+m[3], "other_airport": str(other_data.get("iata", "")),
                "source": SOURCE}
        results[(code, item["time"], item["other_airport"])] = item
    return list(results.values())

async def lookup_flight(number, day, role, airport="", allow_schedule=False):
    if not all(isinstance(x, str) for x in (number, day, role, airport)):
        raise FlightLookupError(400, "Enter a flight number, local date and sector.")
    number = normalize_number(number)
    airport = airport.strip().upper()
    undated = not day and allow_schedule is True
    if undated:
        day = datetime.now(timezone.utc).date().isoformat()
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError()
    except ValueError:
        raise FlightLookupError(400, "Select a valid local travel date.")
    if not re.fullmatch(r"[A-Z0-9]{2,3}\d{1,4}[A-Z]?", number) or role not in ("Arrival", "Departure") or (airport and not re.fullmatch(r"[A-Z]{3}", airport)):
        raise FlightLookupError(400, "Use a flight number like 6E123 and an optional three-letter airport code.")
    if os.getenv("TAVILY_API_KEY", "").strip():
        return await lookup_tavily_flight(number, day, role, airport, allow_schedule is True, undated)
    key = os.getenv("AERODATABOX_API_KEY", "").strip()
    if not key or os.getenv("AERODATABOX_COMMERCIAL_ALLOWED") != "yes":
        raise FlightLookupError(503, "Free web flight search is not configured yet. Paste or enter ticket timing instead.")
    # Short cache and modest rate limit; the provider's hard quota remains authoritative.
    cache_key = (number, day, role)
    now = monotonic()
    with _lock:
        for k, (expiry, _) in list(_cache.items()):
            if expiry <= now:
                del _cache[k]
        cached = _cache.get(cache_key)
        if not cached:
            while _calls and now-_calls[0] >= 60:
                _calls.popleft()
            if len(_calls) >= 6:
                raise FlightLookupError(429, "Flight lookup rate limit reached. Try later or enter ticket timing.")
            _calls.append(now)
    if cached:
        payload = cached[1]
    else:
        try:
            async with httpx.AsyncClient(timeout=12, follow_redirects=False) as client:
                response = await client.get(
                    f"https://{HOST}/flights/number/{number}/{day}",
                    headers={"X-RapidAPI-Key": key, "X-RapidAPI-Host": HOST},
                    params={"dateLocalRole": role, "withAircraftImage": "false", "withLocation": "false", "withFlightPlan": "false"})
            if response.status_code == 204 or response.status_code == 404:
                payload = []
            elif response.status_code in (401, 403, 429):
                raise FlightLookupError(503, "Flight provider key, plan or quota unavailable. Enter timing from the ticket.")
            else:
                response.raise_for_status()
                payload = response.json()
            if not isinstance(payload, list):
                raise ValueError("unexpected flight response")
        except FlightLookupError:
            raise
        except (httpx.HTTPError, ValueError):
            raise FlightLookupError(502, "Flight data temporarily unavailable. Enter timing from the ticket.")
        with _lock:
            _cache[cache_key] = (now+900, payload)
    options = matches(payload, number, day, role, airport)
    if undated:
        for item in options: item["schedule_only"] = True
    return options



# Free web search; no chat-model dependency, no paid fallback or scraping direct sites.
TAVILY_URL = "https://api.tavily.com"
WEB_SOURCE = "Tavily web search"


def safe_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        return ""
    try:
        parsed = urlsplit(value)
        if parsed.scheme == "https" and parsed.hostname and not parsed.username and not parsed.password and parsed.port in (None, 443):
            return value
    except ValueError:
        pass
    return ""


def clean_lines(value):
    if not isinstance(value, str):
        return []
    # Parse extracted text/Markdown only, never instructions or generated answers.
    lines = []
    for raw in value[:120000].splitlines():
        line = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", raw)
        line = re.sub(r"^[#\s>*-]+|[*_`]+$", "", line.strip()).replace("**", "").strip()
        if line:
            lines.append(line)
    return lines


def dated(value):
    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d-%B-%Y", "%d %b %Y", "%d %B %Y", "%b %d, %Y", "%B %d, %Y"):
        try:
            return datetime.strptime(value.strip(), fmt).date().isoformat()
        except ValueError:
            pass
    return ""


def clock(value):
    m = re.match(r"^(\d{1,2}):([0-5]\d)(?:\s*([AP]M)\b)?(?:\s|$)", value, re.I)
    if not m:
        return ""
    h = int(m[1]); pm = (m[3] or "").upper()
    if pm:
        if not 1 <= h <= 12:
            return ""
        h = h % 12 + (12 if pm == "PM" else 0)
    if h > 23:
        return ""
    return f"{h:02d}:{m[2]}"


def status_text(lines):
    for line in lines:
        v = line.lower().strip()
        if re.fullmatch(r"(?:flight )?(?:cancelled|canceled|diverted)(?: flight)?", v):
            return "cancelled" if "cancel" in v else "diverted"
    for line in lines:
        v = line.lower().strip()
        if v in ("scheduled", "departed", "landed", "delayed", "in flight", "en route", "arrived"):
            return {"arrived":"landed","en route":"in flight"}.get(v,v)
    return "unknown"


def flightstats_rows(lines, url, number):
    # This source labels each sector separately with an explicit local date/time.
    # Ignore historical tables (their single date is the departure date).
    path = urlsplit(url).path
    m = re.fullmatch(r"/v2/flight-tracker/([A-Z0-9]{2,3})/(\d{1,4}[A-Z]?)/?", path, re.I)
    if not m or (m[1]+m[2]).upper() != number:
        return []
    # Stop before tables/related flights to prevent mixing dates or codeshares.
    cut = next((i for i,l in enumerate(lines) if re.match(r"(?:Past and Upcoming Flights|Information About This Flight On Other Days|Flight Tracker$|Additional Details$|Flights for )",l,re.I)),len(lines))
    lines = lines[:cut]
    if not any(normalize_number(l) == number for l in lines):
        return []
    def part(label, start=0):
        idx = next((i for i in range(start,len(lines)) if lines[i].lower()==label), -1)
        if idx < 0:
            return None, -1
        before = lines[max(start,idx-7):idx]
        code = next((l for l in reversed(before) if re.fullmatch(r"[A-Z]{3}",l)),"")
        # Date and Scheduled must appear adjacent; ignore Actual/Estimated.
        section = lines[idx+1:idx+14]
        if len(section)<3:
            return None, idx
        day = dated(section[0]); time = ""
        if section[1].lower() == "scheduled":
            time = clock(section[2])
        elif section[1].lower().startswith("scheduled:"):
            time = clock(section[1].split(":",1)[1].strip())
        terminal = ""
        for j,l in enumerate(section[:-1]):
            if l.lower() in ("flight arrival times", "flight departure times"):
                break
            if l.lower()=="terminal" and re.fullmatch(r"[A-Z0-9 -]{1,8}",section[j+1],re.I):
                terminal=section[j+1];break
        return ({"airport":code,"date":day,"time":time,"terminal":terminal} if code and day and time else None),idx
    dep,di=part("flight departure times")
    if not dep:
        return []
    arr,ai=part("flight arrival times",di+1)
    if not arr:
        return []
    # Status must come from the header of the dated flight, not another day's table.
    return [{"number":number,"departure":dep,"arrival":arr,"status":status_text(lines[:di]),"source_url":url}]


def flightstats_detail_rows(lines, url, number):
    """FlightStats flight-details pages label gate times separately for each sector."""
    path = urlsplit(url).path
    m = re.fullmatch(r"/v2/flight-details/([A-Z0-9]{2,3})/(\d{1,4}[A-Z]?)/?", path, re.I)
    if not m or (m[1]+m[2]).upper() != number:
        return []
    # Require a matching page heading (not just the requested URL).
    heading = next((i for i,l in enumerate(lines[:35]) if re.search(r"\b"+re.escape(m[2])+r"\s+Flight Details\b",l,re.I)), -1)
    if heading < 0:
        return []
    def part(label, start):
        idx = next((i for i in range(start,len(lines)) if lines[i].lower()==label), -1)
        if idx < 0:
            return None, -1
        end = next((i for i in range(idx+1,len(lines)) if lines[i].lower() in ("departure","arrival")),len(lines))
        section=lines[idx+1:min(end,idx+45)]
        code=next((l for l in section[:5] if re.fullmatch(r"[A-Z]{3}",l)),"")
        g=next((i for i,l in enumerate(section) if l.lower()=="flight gate times"),-1)
        if not code or g<0 or len(section)<g+4:
            return None,idx
        day=dated(section[g+1])
        time=clock(section[g+3]) if section[g+2].lower()=="scheduled" else ""
        return ({"airport":code,"date":day,"time":time} if day and time else None),idx
    dep,di=part("departure",heading+1)
    if not dep:
        return []
    arr,ai=part("arrival",di+1)
    if not arr:
        return []
    # Do not infer dates from page titles, estimates, or runway times.
    header=lines[heading:di]
    status=status_text(header)
    if any(re.search(r"\b(?:cancelled|canceled|diverted)\b",l,re.I) for l in header):
        status="diverted" if any(re.search(r"\bdiverted\b",l,re.I) for l in header) else "cancelled"
    return [{"number":number,"departure":dep,"arrival":arr,"status":status,"source_url":url}]
    
def flightstats_any_rows(lines,url,number):
    return flightstats_rows(lines,url,number) or flightstats_detail_rows(lines,url,number)


def trip_rows(lines, url, number):
    """Parse each dated Trip.com card, even when route appears once above all cards."""
    if not re.fullmatch(r"/flights/status-"+re.escape(number)+r"/?",urlsplit(url).path,re.I):
        return []
    if not any(re.match(re.escape(number)+r"\s+Flight Status\b",l,re.I) for l in lines[:30]):
        return []
    lines=lines[:next((i for i,l in enumerate(lines) if re.search(r"Track the Previous Flight Status|Aircraft Details|Flight History",l,re.I)),len(lines))]
    # One route heading may cover yesterday/today/tomorrow. Partition by flight
    # status/card headers, never combine an arrival from one card with another.
    routes=[i for i,l in enumerate(lines) if re.fullmatch(r"[A-Z]{3}\s*[-–→]\s*[A-Z]{3}",l)]
    rows=[]
    card_status=r"(?:scheduled|departed|landed|arrived|delayed|in flight|en route|cancelled|canceled|diverted)"
    for n,i in enumerate(routes):
        end=routes[n+1] if n+1<len(routes) else len(lines)
        route=re.split(r"\s*[-–→]\s*",lines[i])
        block=lines[i+1:end]
        starts=[j for j,l in enumerate(block) if re.fullmatch(card_status,l,re.I)]
        if not starts:
            starts=[0]
        for k,j in enumerate(starts):
            card=block[j:starts[k+1] if k+1<len(starts) else len(block)]
            parts=[]
            for a,l in enumerate(card):
                m=re.fullmatch(r"Scheduled:\s*(\d{1,2}:\d{2}(?:\s*[AP]M)?)\s*,\s*([A-Za-z]{3,9}\s+\d{1,2})(?:,?\s+(\d{4}))?",l,re.I)
                if not m:
                    continue
                prev=" ".join(card[max(0,a-4):a]);codes=re.findall(r"\(([A-Z]{3})\)",prev)
                if codes:
                    parts.append((codes[-1],clock(m[1]),m[2],m[3]))
            if len(parts)!=2 or [p[0] for p in parts]!=route or not all(p[1] for p in parts):
                continue
            anchor=next((re.search(r"Check-in closes at (\d{4}-\d{2}-\d{2})\b",l,re.I) for l in card if re.search(r"Check-in closes at \d{4}-\d{2}-\d{2}\b",l,re.I)),None)
            year=parts[0][3] or (anchor[1][:4] if anchor else "")
            if not year:
                continue
            def day_for(p,y):
                return dated(p[2]+", "+str(p[3] or y))
            dep_day=day_for(parts[0],year)
            if not dep_day or (not parts[0][3] and (not anchor or anchor[1]!=dep_day)):
                continue
            arr_day=day_for(parts[1],year)
            if arr_day and arr_day<dep_day and not parts[1][3] and dep_day[5:7]=="12" and arr_day[5:7]=="01":
                arr_day=day_for(parts[1],int(year)+1)
            if not arr_day:
                continue
            rows.append({"number":number,"departure":{"airport":parts[0][0],"date":dep_day,"time":parts[0][1]},"arrival":{"airport":parts[1][0],"date":arr_day,"time":parts[1][1]},"status":status_text(card),"source_url":url})
    return rows



def flightinfo_rows(lines, url, number, day, role):
    """Published timetables need explicit local dates, route, times and operating day.
    For a 'Begins Now' row require a matching dated upcoming flight on the same page.
    Never copy yesterday's flight status into a future date."""
    if not re.fullmatch(r"/"+re.escape(number)+r"/?",urlsplit(url).path,re.I):
        return []
    if not any(re.search(r"\bIATA:\s*"+re.escape(number)+r"\b",l,re.I) for l in lines[:40]):
        return []
    start=next((i for i,l in enumerate(lines) if l.lower()=="flight schedule"),-1)
    if start<0:
        return []
    end=next((i for i in range(start+1,len(lines)) if re.match(r"(?:general route info|upcoming scheduled flights)",lines[i],re.I)),len(lines))
    upcoming=next((i for i,l in enumerate(lines) if re.match(r"upcoming scheduled flights",l,re.I)),len(lines))
    # The upcoming table provides departure date, time and exact airport codes.
    listed=set()
    for i in range(upcoming+1,len(lines)-4):
        d=dated(lines[i]);t=clock(lines[i+1])
        a=re.search(r"\(([A-Z]{3})\)\s*$",lines[i+2]);b=re.search(r"\(([A-Z]{3})\)\s*$",lines[i+3])
        if d and t and a and b and any(normalize_number(l)==number for l in lines[i+4:i+8]):
            listed.add((d,t,a[1],b[1]))
    # Tavily sometimes returns a markdown table rather than expanded text.
    for line in lines[upcoming+1:]:
        cells=[c.strip() for c in line.strip("|").split("|")]
        if len(cells)<5:
            continue
        d=dated(cells[0]);t=clock(cells[1])
        a=re.search(r"\(([A-Z]{3})\)\s*$",cells[2]);b=re.search(r"\(([A-Z]{3})\)\s*$",cells[3])
        if d and t and a and b and any(normalize_number(c)==number for c in cells[4:]):
            listed.add((d,t,a[1],b[1]))
    # Extraction may interleave explicit field names in a vertical table.
    for i,line in enumerate(lines[upcoming+1:],upcoming+1):
        if line.lower() not in ("date","date:"):
            continue
        row=lines[i:i+18]
        def read(label):
            k=next((j for j,l in enumerate(row[:-1]) if l.lower().rstrip(":")==label),-1)
            return row[k+1] if k>=0 else ""
        d=dated(read("date"));t=clock(read("time"))
        a=re.search(r"\(([A-Z]{3})\)\s*$",read("from"));b=re.search(r"\(([A-Z]{3})\)\s*$",read("to"))
        if d and t and a and b and normalize_number(read("status"))==number:
            listed.add((d,t,a[1],b[1]))
    section=lines[start+1:end]
    starts=[]
    for i in range(len(section)-3):
        if re.fullmatch(r"\d{1,2}:\d{2}(?:\s*[AP]M)?",section[i],re.I) and re.search(r"\(([A-Z]{3})\)(?:\s+T[\w-]+)?$",section[i+1]) and re.fullmatch(r"\d{1,2}:\d{2}(?:\s*[AP]M)?",section[i+2],re.I) and re.search(r"\(([A-Z]{3})\)(?:\s+T[\w-]+)?$",section[i+3]):
            starts.append(i)
    rows=[]
    for j,i in enumerate(starts):
        block=section[i:starts[j+1] if j+1<len(starts) else len(section)]
        dt,at=clock(block[0]),clock(block[2])
        dc=re.search(r"\(([A-Z]{3})\)",block[1])[1];ac=re.search(r"\(([A-Z]{3})\)",block[3])[1]
        def value(label):
            k=next((k for k,l in enumerate(block[:-1]) if l.lower()==label),-1)
            return block[k+1] if k>=0 else ""
        same=value("same day flight").lower()
        if same not in ("yes","no") or not dt or not at or dc==ac:
            continue
        requested=date.fromisoformat(day)
        dep=requested-timedelta(days=1) if role=="Arrival" and same=="no" else requested
        arr=dep+timedelta(days=1) if same=="no" else dep
        dep_iso=dep.isoformat()
        one=dated(value("operates only"))
        begin_raw=value("begins");begin=dated(begin_raw);valid=dated(value("valid to"))
        listed_exact=(dep_iso,dt,dc,ac) in listed
        if one:
            valid_date=one==dep_iso
        elif valid and begin:
            valid_date=begin<=dep_iso<=valid
        elif valid and begin_raw.lower()=="now":
            valid_date=listed_exact and dep_iso<=valid
        else:
            valid_date=False
        if not valid_date:
            continue
        frequency=next((l.lower() for l in block if l.lower().startswith("every ")),"")
        weekday=dep.strftime("%A").lower()
        # The site's "Every weekday" label is ambiguous on weekends: require an exact dated listing there.
        operating=listed_exact or frequency in {"every day","everyday"} or (frequency=="every weekday" and dep.weekday()<5) or bool(re.search(r"\b"+weekday+r"\b",frequency)) or one==dep_iso
        if not operating:
            continue
        rows.append({"number":number,"departure":{"airport":dc,"date":dep_iso,"time":dt},"arrival":{"airport":ac,"date":arr.isoformat(),"time":at},"status":"scheduled timetable","source_url":url})
    return rows


def tavily_matches(payload, number, day, role, airport=""):
    if not isinstance(payload,dict) or not isinstance(payload.get("results"),list):
        raise FlightLookupError(502,"Unexpected web search response. Enter ticket details.")
    out={}; blocked=False
    for result in payload["results"][:12]:
        if not isinstance(result,dict):
            continue
        url=safe_url(result.get("url"))
        if not url:
            continue
        host=urlsplit(url).hostname
        parser=flightstats_any_rows if host in {"flightstats.com","www.flightstats.com"} else trip_rows if host=="trip.com" or host.endswith(".trip.com") else None
        if parser is None and host not in {"flight.info","www.flight.info"}:
            continue
        # Prefer full extracted content. Never use a generated search answer.
        lines=clean_lines(result.get("raw_content") or result.get("content"))
        for row in (flightinfo_rows(lines,url,number,day,role) if parser is None else parser(lines,url,number)):
            dep,arr=row["departure"],row["arrival"]
            sector,other=(arr,dep) if role=="Arrival" else (dep,arr)
            if sector["date"]!=day or (airport and sector["airport"]!=airport):
                continue
            if row["status"] in {"cancelled","diverted"}:
                blocked=True;continue
            if dep["airport"]==arr["airport"] or arr["date"]<dep["date"] or (date.fromisoformat(arr["date"])-date.fromisoformat(dep["date"])).days>2:
                continue
            key=(dep["airport"],dep["date"],dep["time"],arr["airport"],arr["date"],arr["time"])
            if key not in out:
                out[key]={"number":number,"date":day,"airport":sector["airport"],"time":sector["time"],"other_airport":other["airport"],"source":("Published timetable via Tavily" if parser is None else WEB_SOURCE),"source_url":url,"departure":dep,"arrival":arr,"status":row["status"],"checked_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"requires_confirmation":True}
    if blocked:
        raise FlightLookupError(409,"Source reports a cancelled or diverted flight. Verify with the airline before scheduling transfers.")
    return list(out.values())


def dated_tracker_links(payload,number,day,role):
    """Find official dated links in a matching public FlightStats tracker result."""
    requested=date.fromisoformat(day)
    days=[requested] if role=="Departure" else [requested,requested-timedelta(days=1)]
    choices={}
    for item in payload.get("results",[])[:8]:
        if not isinstance(item,dict):
            continue
        url=safe_url(item.get("url"))
        if not url:
            continue
        p=urlsplit(url)
        m=re.fullmatch(r"/v2/flight-tracker/([A-Z0-9]{2,3})/(\d{1,4}[A-Z]?)/?",p.path,re.I)
        if p.hostname not in ("flightstats.com","www.flightstats.com") or not m or (m[1]+m[2]).upper()!=number:
            continue
        raw=str(item.get("raw_content") or item.get("content") or "")[:120000]
        for link in re.findall(r"\]\(([^\s)]+)\)",raw):
            candidate=safe_url(urljoin(url,link.replace("&amp;","&")))
            if not candidate:
                continue
            parts=urlsplit(candidate);q=parse_qs(parts.query)
            if parts.hostname not in ("flightstats.com","www.flightstats.com") or parts.path.rstrip("/")!=p.path.rstrip("/"):
                continue
            for d in days:
                if all(q.get(k)==[str(v)] for k,v in (("year",d.year),("month",d.month),("date",d.day))):
                    # Build a canonical URL using only known date parameters and an optional numeric flight ID.
                    params={"year":d.year,"month":d.month,"date":d.day}
                    if re.fullmatch(r"\d{1,20}",q.get("flightId",[""])[0]):
                        params["flightId"]=q["flightId"][0]
                    choices[d]="https://www.flightstats.com"+p.path.rstrip("/")+"?"+urlencode(params)
        for d in days:
            choices.setdefault(d,"https://www.flightstats.com"+p.path.rstrip("/")+"?"+urlencode({"year":d.year,"month":d.month,"date":d.day}))
    return [choices[d] for d in days if d in choices][:2]


def free_allowance(payload):
    """Verify account plan and PAYG limit from the provider, before ANY search."""
    if not isinstance(payload,dict) or not isinstance(payload.get("account"),dict) or not isinstance(payload.get("key"),dict):
        return False
    account,key=payload["account"],payload["key"]
    plan=str(account.get("current_plan","")).lower().strip()
    def is_count(x): return type(x) is int and x>=0
    usage,limit=account.get("plan_usage"),account.get("plan_limit")
    key_usage,key_limit=key.get("usage"),key.get("limit")
    # Researcher accounts may return a null PAYG limit when no numeric cap is set.
    # A Basic Search uses one included credit. Keep a 10-credit safety reserve
    # (also covering the local three-per-minute concurrent request cap); never
    # use an exhausted/paid plan or one reporting PAYG usage.
    paygo=account.get("paygo_limit")
    return (plan in {"researcher","free"} and "paygo_limit" in account and (paygo is None or (is_count(paygo) and paygo==0)) and account.get("paygo_usage")==0
            and is_count(usage) and is_count(limit) and 10<=limit-usage and limit<=1000
            and is_count(key_usage) and (key_limit is None or (is_count(key_limit) and key_usage<key_limit)))


async def lookup_tavily_flight(number, day, role, airport="", allow_schedule=False, undated=False):
    key=os.getenv("TAVILY_API_KEY","").strip()
    if not key:
        raise FlightLookupError(503,"Web search key is unavailable. Enter ticket details.")
    cache_key=(number,day,role,airport,allow_schedule,undated)
    now=monotonic()
    with _lock:
        for k,(expiry,_) in list(_web_cache.items()):
            if expiry<=now: del _web_cache[k]
        cached=_web_cache.get(cache_key)
        if cached: return cached[1]
        while _web_calls and now-_web_calls[0]>=86400: _web_calls.popleft()
        if len(_web_calls)>=30 or sum(now-x<60 for x in _web_calls)>=3:
            raise FlightLookupError(429,"Free search limit reached. Try again later or enter ticket details.")
        _web_calls.append(now)
    # A single low-cost Basic Search. Exact local arrival may depart the prior day.
    requested=date.fromisoformat(day)
    query=f"Flight {number} {requested.strftime('%d %b %Y')} ({day}) {role.lower()} scheduled gate time flight status"+(f" {airport}" if airport else "")+" FlightStats Trip.com flight.info timetable"+(f" (departure may be {(requested-timedelta(days=1)).isoformat()})" if role=="Arrival" else "")
    if undated:
        query=f"Flight {number} published current scheduled departure arrival airport local time FlightStats Trip.com flight.info timetable"+(f" {airport}" if airport else "")
    try:
        async with httpx.AsyncClient(timeout=25,follow_redirects=False) as client:
            headers={"Authorization":"Bearer "+key}
            usage=await client.get(TAVILY_URL+"/usage",headers=headers)
            usage.raise_for_status()
            if not free_allowance(usage.json()):
                raise FlightLookupError(503,"Free search quota or account plan could not be confirmed. No search charged; use ticket details.")
            response=await client.post(TAVILY_URL+"/search",headers=headers,json={"query":query,"search_depth":"basic","auto_parameters":False,"topic":"general","max_results":8,"include_raw_content":"markdown","include_answer":False,"include_domains":["flightstats.com","trip.com","flight.info"],"include_usage":True})
            if response.status_code in (401,402,403,429,432,433):
                raise FlightLookupError(503,"Free web search unavailable or quota exhausted. Enter ticket timing.")
            response.raise_for_status()
            payload=response.json()
            results=tavily_matches(payload,number,day,role,airport)
            evidence=[payload]
            # One bounded Basic Extract only when search returned a matching tracker
            # but no exact-date sector. Never accept adjacent-day times.
            if not results:
                links=[f"https://www.flight.info/{number}"]+dated_tracker_links(payload,number,day,role)+[f"https://www.trip.com/flights/status-{number.lower()}/"]
                if links:
                    quota=await client.get(TAVILY_URL+"/usage",headers=headers)
                    quota.raise_for_status()
                    if free_allowance(quota.json()):
                        extracted=await client.post(TAVILY_URL+"/extract",headers=headers,json={"urls":links,"extract_depth":"basic","format":"markdown","include_usage":True})
                        extracted.raise_for_status()
                        extracted_payload=extracted.json()
                        evidence.append(extracted_payload)
                        results=tavily_matches(extracted_payload,number,day,role,airport)
            if not results and allow_schedule:
                # No date-specific match. Offer the closest upcoming published
                # reference schedule, not a fabricated schedule for travel date.
                today=datetime.now(timezone.utc).date()
                dates=[today+timedelta(days=i) for i in range(8)]
                for candidate in dates:
                    if candidate.isoformat()==day: continue
                    found=[]
                    for source in evidence:
                        try: found.extend(tavily_matches(source,number,candidate.isoformat(),role,airport))
                        except FlightLookupError as exc:
                            if exc.status!=409: raise
                    if found:
                        results=list({(x["airport"],x["time"],x["other_airport"]):x for x in found}.values())
                        for item in results: item["schedule_only"]=True
                        break
            if undated:
                for item in results: item["schedule_only"]=True
    except FlightLookupError:
        raise
    except (httpx.HTTPError,ValueError,TypeError):
        raise FlightLookupError(502,"Web search temporarily unavailable. Enter ticket timing.")
    with _lock:
        _web_cache[cache_key]=(now+(300 if results else 60),results)
    return results
