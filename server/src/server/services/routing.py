"""Road times between places: TomTom Matrix Routing, or a labelled estimate."""

from datetime import timedelta
from math import asin, cos, radians, sin, sqrt

import httpx
from pymongo.database import Database

from server.config import Settings
from server.services.base import ServiceError, fetch_json, point_key
from server.services.cache import get_cached, put_cached

MAX_POINTS = 10  # 10 x 10 is the most cells one quick matrix request should carry.
ROAD_FACTOR = 1.35
ESTIMATE_KMH = 30  # Deliberately slow, to allow for towns and hill roads.
Point = tuple[float, float]


def estimate(a: Point, b: Point) -> dict:
    lat1, lon1, lat2, lon2 = map(radians, (*a, *b))
    h = sin((lat2 - lat1) / 2) ** 2 + cos(lat1) * cos(lat2) * sin((lon2 - lon1) / 2) ** 2
    km = 2 * 6371 * asin(sqrt(h)) * ROAD_FACTOR
    return {"minutes": round(km / ESTIMATE_KMH * 60), "km": round(km, 1), "source": "estimated"}


def _matrix(http: httpx.Client, key: str, points: list[Point]) -> dict[tuple[int, int], dict]:
    places = [{"point": {"latitude": lat, "longitude": lon}} for lat, lon in points]
    reply = fetch_json(
        http,
        "TomTom matrix",
        "POST",
        "https://api.tomtom.com/routing/matrix/2",
        params={"key": key},
        # Typical traffic, not this minute's, so the answer can be reused.
        json={
            "origins": places,
            "destinations": places,
            "options": {"departAt": "any", "traffic": "historical"},
        },
    )
    return {
        (cell["originIndex"], cell["destinationIndex"]): {
            "minutes": round(cell["routeSummary"]["travelTimeInSeconds"] / 60),
            "km": round(cell["routeSummary"]["lengthInMeters"] / 1000, 1),
            "source": "tomtom",
        }
        for cell in reply["data"]
        if "routeSummary" in cell
    }


def travel_times(
    db: Database, http: httpx.Client, settings: Settings, points: list[Point]
) -> list[list[dict]]:
    """result[i][j] is the trip from points[i] to points[j]."""
    if len(points) > MAX_POINTS:
        raise ValueError(f"At most {MAX_POINTS} places at a time")
    keys = [point_key(*p) for p in points]
    pairs = [(i, j) for i in range(len(points)) for j in range(len(points)) if keys[i] != keys[j]]
    known = {
        (i, j): value
        for i, j in pairs
        if (value := get_cached(db, "travel_times", f"{keys[i]}|{keys[j]}"))
    }

    key = settings.tomtom_api_key.get_secret_value()
    if len(known) < len(pairs) and key:
        try:
            fresh = _matrix(http, key, points)
        except ServiceError:
            fresh = {}
        for i, j in pairs:
            if (i, j) in fresh:
                known[i, j] = fresh[i, j]
                put_cached(
                    db, "travel_times", f"{keys[i]}|{keys[j]}", fresh[i, j], timedelta(days=7)
                )

    same = {"minutes": 0, "km": 0.0, "source": "same_place"}
    return [
        [
            same if keys[i] == keys[j] else known.get((i, j)) or estimate(a, b)
            for j, b in enumerate(points)
        ]
        for i, a in enumerate(points)
    ]
