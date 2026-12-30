from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status

from server.ai.extractor import today_in_india
from server.api.deps import AppSettings, Db, get_current_user
from server.api.places import Http, Name, locate
from server.services import flights, transit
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


def _timetable(kind, source: str, destination: str, day: date, db, http, settings) -> list[dict]:
    if day < today_in_india():
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The date is in the past")
    start = locate(db, http, settings, source)
    end = locate(db, http, settings, destination)
    return kind(db, (start["lat"], start["lon"]), (end["lat"], end["lon"]), day)


@router.get("/trains")
def search_trains(
    source: Name, destination: Name, day: date, db: Db, http: Http, settings: AppSettings
) -> dict:
    found = _timetable(transit.trains, source, destination, day, db, http, settings)
    return {"trains": found, "note": "Stored timetable. Confirm timings on IRCTC before booking."}


@router.get("/buses")
def search_buses(
    source: Name, destination: Name, day: date, db: Db, http: Http, settings: AppSettings
) -> dict:
    found = _timetable(transit.buses, source, destination, day, db, http, settings)
    return {"buses": found, "note": "Unofficial timetable. Confirm with the operator."}
