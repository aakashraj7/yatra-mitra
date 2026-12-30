"""Attractions and hotels from Geoapify. Hotels come without prices."""

from datetime import timedelta

import httpx
from pymongo.database import Database

from server.config import Settings
from server.services.base import ServiceError, fetch_json, point_key
from server.services.cache import cached

ATTRACTIONS = (
    "tourism.sights,tourism.attraction,entertainment.museum,entertainment.zoo,"
    "entertainment.theme_park,natural.mountain.peak,leisure.park"
)
# Temples, churches and mosques are listed separately from sights. There are thousands,
# so only well-known ones are kept.
WORSHIP = "religion.place_of_worship,natural.water"  # Lakes and dams too.
HOTELS = "accommodation.hotel,accommodation.guest_house,accommodation.motel,accommodation.hostel"
# Statues and street art drown out real sights.
SKIP = ("tourism.attraction.artwork", "tourism.attraction.clock")


def _search(
    http: httpx.Client, settings: Settings, categories: str, lat: float, lon: float, radius_km: int,
    limit: int = 100,
) -> list[dict]:
    key = settings.geoapify_api_key.get_secret_value()
    if not key:
        raise ServiceError("Geoapify key is not set")
    features = fetch_json(
        http,
        "Geoapify places",
        "GET",
        "https://api.geoapify.com/v2/places",
        retries=2,
        params={
            "categories": categories,
            "filter": f"circle:{lon},{lat},{radius_km * 1000}",
            "bias": f"proximity:{lon},{lat}",
            "limit": limit,
            "lang": "en",
            "apiKey": key,
        },
    )["features"]
    return [f["properties"] for f in features]


def _is_notable(place: dict) -> bool:
    """Places with a Wikipedia or Wikidata entry are usually worth visiting."""
    raw = place.get("datasource", {}).get("raw", {})
    return any(k in raw or k in place.get("wiki_and_media", {}) for k in ("wikidata", "wikipedia"))


def _fame(place: dict) -> int:
    """Famous places have their name recorded in many languages."""
    raw = place.get("datasource", {}).get("raw", {})
    return sum(key.startswith("name:") for key in raw)


def clean(found: list[dict], limit: int) -> list[dict]:
    """Drop unnamed, unwanted and repeated places; notable ones come first."""
    seen: set[str] = set()
    result = []
    for place in sorted(found, key=lambda p: (not _is_notable(p), -_fame(p))):
        name = (place.get("name") or "").strip()
        entry_id = place.get("datasource", {}).get("raw", {}).get("wikidata")
        categories = place.get("categories", [])
        art = place.get("datasource", {}).get("raw", {}).get("tourism") == "artwork"
        if not name or name.lower() in seen or art or any(c in SKIP for c in categories):
            continue
        if entry_id and entry_id in seen:
            continue
        # Hill country has hundreds of named peaks; keep only the well-known ones.
        if "natural.mountain.peak" in categories and not _is_notable(place):
            continue
        # Ordinary graves are tagged as sights too, including some for pet animals.
        if "tourism.sights.memorial.tomb" in categories and not _is_notable(place):
            continue
        seen.add(name.lower())
        if entry_id:
            seen.add(entry_id)
        result.append(
            {
                "name": name,
                "lat": place["lat"],
                "lon": place["lon"],
                "address": place.get("formatted", ""),
                "categories": categories,
                "notable": _is_notable(place),
                "source": "geoapify",
            }
        )
    return result[:limit]


def attractions(
    db: Database, http: httpx.Client, settings: Settings, lat: float, lon: float
) -> list[dict]:
    def fetch() -> list[dict]:
        sights = _search(http, settings, ATTRACTIONS, lat, lon, 40, 500)
        worship = filter(_is_notable, _search(http, settings, WORSHIP, lat, lon, 40, 500))
        nearest_first = sorted([*sights, *worship], key=lambda p: p.get("distance", 0))
        # A long list, so the ranking step has the famous ones to choose from.
        return clean(nearest_first, 80)

    return cached(db, "search_logs", f"attractions4:{point_key(lat, lon)}", timedelta(days=30), fetch)


def hotels(
    db: Database, http: httpx.Client, settings: Settings, lat: float, lon: float
) -> list[dict]:
    return cached(
        db,
        "search_logs",
        f"hotels:{point_key(lat, lon)}",
        timedelta(days=30),
        lambda: clean(_search(http, settings, HOTELS, lat, lon, 10), 20),
    )
