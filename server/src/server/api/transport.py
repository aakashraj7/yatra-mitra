from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status

from server.ai.extractor import today_in_india
from server.api.deps import AppSettings, Db, get_current_user
from server.api.places import Http, Name, locate
from server.services import flights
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
        "note": "Fares are per adult, seen recently by other travellers. Confirm before booking.",
    }
