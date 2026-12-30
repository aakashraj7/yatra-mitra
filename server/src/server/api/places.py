from datetime import date
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from server.api.deps import AppSettings, Db, get_current_user
from server.services import places, routing, weather
from server.services.base import ServiceError
from server.services.geocoding import geocode

# Every route here spends free API quota, so all of them need a login.
router = APIRouter(prefix="/api/places", tags=["places"], dependencies=[Depends(get_current_user)])

Name = Annotated[str, Query(min_length=2, max_length=100)]


def get_http(request: Request) -> httpx.Client:
    return request.app.state.http


Http = Annotated[httpx.Client, Depends(get_http)]


def locate(db, http, settings, name: str) -> dict:
    try:
        place = geocode(db, http, settings, name)
    except ServiceError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Location search is unavailable"
        ) from None
    if place is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Could not find '{name}' in India")
    return place


@router.get("/search")
def search(destination: Name, db: Db, http: Http, settings: AppSettings) -> dict:
    place = locate(db, http, settings, destination)
    try:
        return {
            "location": place,
            "attractions": places.attractions(db, http, settings, place["lat"], place["lon"]),
            "hotels": places.hotels(db, http, settings, place["lat"], place["lon"]),
        }
    except ServiceError:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "Place search is unavailable"
        ) from None


@router.get("/weather")
def forecast(
    destination: Name, start: date, end: date, db: Db, http: Http, settings: AppSettings
) -> dict:
    place = locate(db, http, settings, destination)
    try:
        days = weather.forecast(db, http, place["lat"], place["lon"], start, end)
    except ServiceError:
        days = []  # Weather is optional: never block a trip on it.
    return {"location": place, "days": days}


class Point(BaseModel):
    lat: float = Field(ge=6, le=38)
    lon: float = Field(ge=68, le=98)


class TravelTimesRequest(BaseModel):
    points: list[Point] = Field(min_length=2, max_length=routing.MAX_POINTS)


@router.post("/travel-times")
def travel_times(body: TravelTimesRequest, db: Db, http: Http, settings: AppSettings) -> dict:
    points = [(p.lat, p.lon) for p in body.points]
    return {"times": routing.travel_times(db, http, settings, points)}
