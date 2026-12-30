from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from server.ai.extractor import today_in_india
from server.ai.llm_service import LLMService
from server.api.deps import AppSettings, Db, get_current_user
from server.api.places import Http, Name, locate
from server.api.trips import get_llm
from server.services import fares, flights, routing, transit
from server.services.base import ServiceError

router = APIRouter(
    prefix="/api/transport", tags=["transport"], dependencies=[Depends(get_current_user)]
)


@router.get("/flights")
def search_flights(
    source: Name, destination: Name, day: date, db: Db, http: Http, settings: AppSettings
) -> dict:
    if day < today_in_india():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The date is in the past")
    start = locate(db, http, settings, source)
    end = locate(db, http, settings, destination)
    try:
        origin = flights.nearest_airport(db, http, start["lat"], start["lon"])
        arrival = flights.nearest_airport(db, http, end["lat"], end["lon"])
        found = []
        if origin and arrival and origin["city_code"] != arrival["city_code"]:
            codes = origin["city_code"], arrival["city_code"]
            found = flights.fares(db, http, settings, *codes, day)
    except ServiceError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Flight search is unavailable"
        ) from None
    return {
        "from_airport": origin,
        "to_airport": arrival,
        "flights": found,
        "note": "Fares are per adult and can change. Confirm before booking.",
    }


Llm = Annotated[LLMService, Depends(get_llm)]


def _timetable(
    kind, source: str, destination: str, day: date, db, http, settings
) -> tuple[list[dict], float]:
    """The matching journeys, and the rough road distance used for fare estimates."""
    if day < today_in_india():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The date is in the past")
    start = locate(db, http, settings, source)
    end = locate(db, http, settings, destination)
    a, b = (start["lat"], start["lon"]), (end["lat"], end["lon"])
    return kind(db, a, b, day), routing.estimate(a, b)["km"]


@router.get("/trains")
def search_trains(
    source: Name, destination: Name, day: date, db: Db, http: Http, settings: AppSettings
) -> dict:
    found, km = _timetable(transit.trains, source, destination, day, db, http, settings)
    return {
        "trains": [{**train, "fare": fares.train_fare(km, train["name"])} for train in found],
        "note": "Stored timetable and estimated fares. Confirm both on IRCTC before booking.",
        "booking_url": "https://www.irctc.co.in/",
    }


@router.get("/buses")
def search_buses(
    source: Name,
    destination: Name,
    day: date,
    db: Db,
    http: Http,
    settings: AppSettings,
    llm: Llm,
) -> dict:
    found, km = _timetable(transit.buses, source, destination, day, db, http, settings)
    fare = None
    if found:
        fare = fares.bus_fare(db, http, settings, llm, source, destination, km)
    return {
        "buses": found,
        "fare_per_adult": fare,
        "note": "Unofficial timetable. Confirm times and fare with the operator.",
    }
