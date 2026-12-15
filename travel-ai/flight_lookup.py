"""Date-specific staff flight schedule lookup. No guest data leaves the studio."""
import os
import re
from datetime import date
from collections import deque
from threading import Lock
from time import monotonic
import httpx

HOST = "aerodatabox.p.rapidapi.com"
SOURCE = "AeroDataBox"
_lock = Lock()
_calls = deque()
_cache = {}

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

async def lookup_flight(number, day, role, airport=""):
    if not all(isinstance(x, str) for x in (number, day, role, airport)):
        raise FlightLookupError(400, "Enter a flight number, local date and sector.")
    number = normalize_number(number)
    airport = airport.strip().upper()
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError()
    except ValueError:
        raise FlightLookupError(400, "Select a valid local travel date.")
    if not re.fullmatch(r"[A-Z0-9]{2,3}\d{1,4}[A-Z]?", number) or role not in ("Arrival", "Departure") or (airport and not re.fullmatch(r"[A-Z]{3}", airport)):
        raise FlightLookupError(400, "Use a flight number like 6E123 and an optional three-letter airport code.")
    key = os.getenv("AERODATABOX_API_KEY", "").strip()
    if not key or os.getenv("AERODATABOX_COMMERCIAL_ALLOWED") != "yes":
        raise FlightLookupError(503, "Licensed flight data connection is not configured. Paste or enter ticket timing instead.")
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
    return matches(payload, number, day, role, airport)
