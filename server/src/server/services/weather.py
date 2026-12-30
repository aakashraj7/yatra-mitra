"""Daily forecast from Open-Meteo, which covers about 16 days ahead."""

from datetime import date, timedelta

import httpx
from pymongo.database import Database

from server.services.base import fetch_json, point_key
from server.services.cache import cached

FORECAST_DAYS = 16


def forecast(
    db: Database, http: httpx.Client, lat: float, lon: float, start: date, end: date
) -> list[dict]:
    """Days between start and end that have a forecast. Later days are left out."""

    def fetch() -> list[dict]:
        daily = fetch_json(
            http,
            "Open-Meteo",
            "GET",
            "https://api.open-meteo.com/v1/forecast",
            params={
                "latitude": lat,
                "longitude": lon,
                "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
                "timezone": "Asia/Kolkata",
                "forecast_days": FORECAST_DAYS,
            },
        )["daily"]
        return [
            {"date": day, "max_c": high, "min_c": low, "rain_chance": rain}
            for day, high, low, rain in zip(
                daily["time"],
                daily["temperature_2m_max"],
                daily["temperature_2m_min"],
                daily["precipitation_probability_max"],
            )
        ]

    days = cached(db, "search_logs", f"weather:{point_key(lat, lon)}", timedelta(hours=3), fetch)
    return [d for d in days if start.isoformat() <= d["date"] <= end.isoformat()]
