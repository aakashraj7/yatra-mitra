"""Flight fares: Travelpayouts first (fares other people found recently), then SerpApi's
Google Flights search, which has a small monthly limit."""

from datetime import date, timedelta

import httpx
from pymongo.database import Database

from server.config import Settings
from server.services.base import ServiceError, fetch_json
from server.services.cache import cached
from server.services.routing import estimate

MAX_AIRPORT_KM = 250
# A bigger airport this much farther away still beats a small one with few flights.
DETOUR_KM = 30


def _indian_airports(db: Database, http: httpx.Client) -> list[dict]:
    def fetch() -> list[dict]:
        rows = fetch_json(
            http, "Airport list", "GET", "https://api.travelpayouts.com/data/en/airports.json"
        )
        return [
            {
                "code": a["code"],
                # One city code covers all of a city's airports when searching fares.
                "city_code": a.get("city_code") or a["code"],
                "name": a.get("name") or a["code"],
                **a["coordinates"],
            }
            for a in rows
            if a.get("country_code") == "IN"
            and a.get("flightable")
            and a.get("iata_type") == "airport"
            and a.get("coordinates")
        ]

    return cached(db, "search_logs", "airports:IN", timedelta(days=30), fetch)


def nearest_airport(db: Database, http: httpx.Client, lat: float, lon: float) -> dict | None:
    def distance(airport: dict) -> float:
        return estimate((lat, lon), (airport["lat"], airport["lon"]))["km"]

    nearby = sorted(
        (a for a in _indian_airports(db, http) if distance(a) <= MAX_AIRPORT_KM), key=distance
    )
    if not nearby:
        return None
    close = [a for a in nearby if distance(a) <= distance(nearby[0]) + DETOUR_KM]
    airport = next((a for a in close if "International" in a["name"]), nearby[0])
    return {
        "code": airport["code"],
        "city_code": airport["city_code"],
        "name": airport["name"],
        "road_km": distance(airport),
    }


def _travelpayouts(
    db: Database, http: httpx.Client, token: str, origin: str, destination: str, day: date
) -> list[dict]:
    def fetch() -> list[dict]:
        reply = fetch_json(
            http,
            "Travelpayouts",
            "GET",
            "https://api.travelpayouts.com/aviasales/v3/prices_for_dates",
            params={
                "origin": origin,
                "destination": destination,
                "departure_at": day.isoformat(),
                "one_way": "true",
                "currency": "inr",
                "sorting": "price",
                "limit": 10,
            },
            headers={"X-Access-Token": token},
        )
        return [
            {
                "airline": f["airline"],
                "flight_number": str(f.get("flight_number", "")),
                "departure_at": f["departure_at"],
                "duration_minutes": f.get("duration_to") or f.get("duration"),
                "stops": f.get("transfers", 0),
                "price_inr": f["price"],
                "source": "travelpayouts_recent_fare",
            }
            for f in reply.get("data", [])
        ]

    key = f"flights:{origin}:{destination}:{day.isoformat()}"
    return cached(db, "transport_searches", key, timedelta(hours=6), fetch)


def _serpapi(
    db: Database, http: httpx.Client, api_key: str, origin: str, destination: str, day: date
) -> list[dict]:
    def fetch() -> dict:
        reply = fetch_json(
            http,
            "SerpApi",
            "GET",
            "https://serpapi.com/search.json",
            params={
                "engine": "google_flights",
                "departure_id": origin,
                "arrival_id": destination,
                "outbound_date": day.isoformat(),
                "type": 2,  # one way
                "currency": "INR",
                "gl": "in",
                "api_key": api_key,
            },
            timeout=45,
        )
        options = reply.get("best_flights", []) + reply.get("other_flights", [])
        found = [
            {
                "airline": o["flights"][0]["airline"],
                "flight_number": o["flights"][0].get("flight_number", ""),
                "departure_at": o["flights"][0]["departure_airport"]["time"],
                "duration_minutes": o.get("total_duration"),
                "stops": len(o["flights"]) - 1,
                "price_inr": o["price"],
                "source": "serpapi_google_flights",
            }
            for o in options
            if o.get("price")
        ]
        # Wrapped so that "no flights" is saved too and not searched for again.
        return {"flights": sorted(found, key=lambda f: f["price_inr"])[:10]}

    key = f"serpapi:{origin}:{destination}:{day.isoformat()}"
    return cached(db, "transport_searches", key, timedelta(hours=6), fetch)["flights"]


def fares(
    db: Database, http: httpx.Client, settings: Settings, origin: str, destination: str, day: date
) -> list[dict]:
    """One-way fares for one adult, cheapest first. Empty if no provider has any."""
    providers = [
        (search, key.get_secret_value())
        for search, key in (
            (_travelpayouts, settings.travelpayouts_api_token),
            (_serpapi, settings.serpapi_api_key),
        )
        if key.get_secret_value()
    ]
    answered = False
    for search, key in providers:
        try:
            if found := search(db, http, key, origin, destination, day):
                return found
            answered = True
        except ServiceError:
            continue
    if not answered:
        raise ServiceError("No flight provider could answer")
    return []
