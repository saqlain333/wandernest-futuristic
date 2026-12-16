"""Shared historical hotel references for travel planning and staff autocomplete."""
import json
import re
from html import escape
from pathlib import Path

_PATH = Path(__file__).resolve().parent.parent / "prototype/data/hotel-catalogue.json"
HOTELS = json.loads(_PATH.read_text(encoding="utf-8"))["destinations"]
_ALIASES = {"Bali": ("Indonesia",), "Baku": ("Azerbaijan",), "Dubai": ("UAE", "United Arab Emirates")}


def _contains(text, name):
    return re.search(r"(?<!\w)" + re.escape(name.casefold()) + r"(?!\w)", text) is not None


def hotel_references(messages):
    """Send hotel names only when the conversation calls for accommodation."""
    query = " ".join(m["content"] for m in messages if m["role"] == "user").casefold()
    if not re.search(r"\b(?:hotels?|resorts?|accommodation|rooms?|villa|stars?|stay)\b|होटल|\d\s*\u2605", query):
        return {}
    references = {}
    for destination, cities in HOTELS.items():
        country_match = any(_contains(query, name) for name in (destination, *_ALIASES.get(destination, ())))
        for city, hotels in cities.items():
            if country_match or _contains(query, city) or any(_contains(query, hotel) for hotel in hotels):
                references.setdefault(destination, {})[city] = hotels
    return references


def hotel_options():
    """One escaped HTML datalist; no extra network request or staff data."""
    options = []
    for cities in HOTELS.values():
        for city, names in cities.items():
            for name in names:
                options.append(f'<option value="{escape(name, quote=True)}" data-city="{escape(city, quote=True)}" label="{escape(city, quote=True)}"></option>')
    return '<datalist id="hotel-catalogue">' + "".join(options) + '</datalist>'

def qualify_hotel_ratings(reply):
    """Prevent unverified star claims in generated itineraries, not questions."""
    if not re.search(r"(?im)^\s*(?:[*#-]+\s*)?(?:day|दिन)\s*0?1\b", reply):
        return reply
    rating = r"(?<!\w)([1-5])\s*[-‐‑‒–—]?\s*(?:stars?\b|★)"
    reply = re.sub(rating + r"\s+(?:hotel|property|resort|accommodation)\b",
                   "hotel (star category to be verified)", reply, flags=re.I)
    return re.sub(rating, r"requested \1-star category (unverified)", reply, flags=re.I)
