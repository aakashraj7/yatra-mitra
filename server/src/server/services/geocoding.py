"""Town name to map location: Nominatim first, Geoapify as backup."""

import re
import threading
import time

import httpx
from pymongo.database import Database

from server.config import Settings
from server.services.base import ServiceError, fetch_json
from server.services.cache import cached

# A name such as "Tiruvannamalai" is both a town and a district; travellers mean the town.
SETTLEMENTS = ("city", "town", "village", "suburb")
# Only these are swapped for a settlement. Otherwise the top result is the best known one.
AREAS = ("state_district", "district", "county")
# Only these kinds of match are destinations: not a shop named "Paris" or a river "Dubai Nadi".
DESTINATIONS = ("boundary", "place", "natural", "tourism", "historic", "leisure", "railway")

# India has small villages with these names, but someone typing them means abroad.
ABROAD = {
    "paris", "london", "dubai", "singapore", "new york", "bangkok", "tokyo", "rome", "bali",
    "maldives", "kathmandu", "colombo", "switzerland", "thailand", "malaysia", "america",
    "usa", "europe", "australia", "canada",
}

# Nominatim allows one request per second for the whole app.
_lock = threading.Lock()
_last_call = 0.0


def normalise(name: str) -> str:
    return re.sub(r"[\s,]+", " ", name).strip().lower()


def _nominatim(http: httpx.Client, settings: Settings, query: str) -> dict | None:
    global _last_call
    with _lock:
        time.sleep(max(0.0, _last_call + 1.0 - time.monotonic()))
        try:
            found = fetch_json(
                http,
                "Nominatim",
                "GET",
                "https://nominatim.openstreetmap.org/search",
                params={"q": query, "format": "jsonv2", "countrycodes": "in", "limit": 5},
                headers={"User-Agent": settings.nominatim_user_agent},
            )
        finally:
            _last_call = time.monotonic()
    found = [
        p
        for p in found
        if p.get("category") in DESTINATIONS and p.get("addresstype") != "local_authority"
    ]
    if not found:
        return None
    place = found[0]
    if place.get("addresstype") in AREAS:
        place = next((p for p in found if p.get("addresstype") in SETTLEMENTS), place)
    return {"lat": float(place["lat"]), "lon": float(place["lon"]), "name": place["display_name"]}


def _geoapify(http: httpx.Client, settings: Settings, query: str) -> dict | None:
    key = settings.geoapify_api_key.get_secret_value()
    if not key:
        return None
    found = fetch_json(
        http,
        "Geoapify geocoding",
        "GET",
        "https://api.geoapify.com/v1/geocode/search",
        params={"text": query, "filter": "countrycode:in", "limit": 1, "apiKey": key},
    )["features"]
    if not found:
        return None
    place = found[0]["properties"]
    if place.get("result_type") in ("amenity", "building", "street"):
        return None
    return {"lat": place["lat"], "lon": place["lon"], "name": place["formatted"]}


def geocode(db: Database, http: httpx.Client, settings: Settings, name: str) -> dict | None:
    """Return {lat, lon, name} for a place in India, or None if there is no such place."""
    query = normalise(name)
    if query in ABROAD:
        return None

    def fetch() -> dict | None:
        try:
            if place := _nominatim(http, settings, query):
                return place
        except ServiceError:
            pass
        return _geoapify(http, settings, query)

    return cached(db, "geocode_cache", f"v4:{query}", None, fetch)
