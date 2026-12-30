"""Build one trip plan from the search services and the calculators above."""

import logging
from datetime import date, timedelta

import httpx
from pymongo.database import Database

from server.ai.llm_service import LLMService
from server.config import Settings
from server.models.trip import TripDetails
from server.optimization import budget_calculator, route_optimizer, transport_ranker
from server.optimization.place_ranker import rank_places
from server.services import fares, flights, places, routing, transit, weather
from server.services.base import ServiceError
from server.services.geocoding import geocode

log = logging.getLogger(__name__)
FLIGHT_FROM_KM = 300
AIRPORT_EXTRA_MINUTES = 180
# Departure hours that leave the days free: go in the morning, come back in the evening.
GOOD_HOURS = {"outbound": range(5, 11), "return": range(16, 24)}
COMFORT = {"flight": 0.9, "3A": 0.8, "CC": 0.8, "SL": 0.55, "bus": 0.45, "road": 0.4}


class PlanError(Exception):
    """The trip cannot be planned. The message is safe to show to the user."""


def _option(mode: str, name: str, departure: str, minutes: int, price: int, comfort: float, source: str) -> dict:
    return {
        "mode": mode,
        "name": name,
        "departure": departure,
        "duration_minutes": max(minutes, 1),
        "price_inr": max(price, 1),
        "comfort": comfort,
        "price_source": source,
    }


def _hour(departure: str) -> int | None:
    """Departures are "HH:MM", or a date and time for flights."""
    clock = departure.replace("T", " ").split(" ")[-1]
    return int(clock[:2]) if clock[:2].isdigit() else None


def _road_times(db, http, settings, points) -> list[list[dict]]:
    """TomTom for the best places; estimates for any beyond one request's size."""
    exact = routing.travel_times(db, http, settings, points[: routing.MAX_POINTS])
    size = len(exact)
    return [
        [
            exact[i][j] if i < size and j < size else routing.estimate(a, b)
            for j, b in enumerate(points)
        ]
        for i, a in enumerate(points)
    ]


def _journeys(
    db: Database, http: httpx.Client, settings: Settings, llm: LLMService,
    names: tuple[str, str], a: dict, b: dict, day: date,
) -> list[dict]:
    """Every way of getting from a to b on that day, one adult each."""
    here, there = (a["lat"], a["lon"]), (b["lat"], b["lon"])
    km = routing.estimate(here, there)["km"]
    options = []
    for train in transit.trains(db, here, there, day):
        fare = fares.train_fare(km, train["name"])
        options.append(
            _option("train", f"{train['number']} {train['name']}", train["departure"],
                    train["duration_minutes"], fare["price_inr"], COMFORT[fare["class"]], "estimated")
        )
    if buses := transit.buses(db, here, there, day, limit=None):
        fare = fares.bus_fare(db, http, settings, llm, *names, km)
        price = (fare["min_inr"] + fare["max_inr"]) // 2
        options += [
            _option("bus", bus["operator"], bus["departure"], bus["duration_minutes"], price,
                    COMFORT["bus"], fare["source"])
            for bus in buses
        ]
    if km > FLIGHT_FROM_KM:
        try:
            origin = flights.nearest_airport(db, http, *here)
            arrival = flights.nearest_airport(db, http, *there)
            if origin and arrival and origin["city_code"] != arrival["city_code"]:
                codes = origin["city_code"], arrival["city_code"]
                options += [
                    _option("flight", f"{f['airline']} {f['flight_number']}", f["departure_at"],
                            (f["duration_minutes"] or 120) + AIRPORT_EXTRA_MINUTES,
                            f["price_inr"], COMFORT["flight"], f["source"])
                    for f in flights.fares(db, http, settings, *codes, day)
                ]
        except ServiceError:
            log.warning("Flights skipped for this plan")
    if not options:
        estimate = routing.estimate(here, there)
        options.append(
            _option("road", "No direct train, bus or flight found", "", estimate["minutes"],
                    round(km * fares.BUS_RATE_PER_KM), COMFORT["road"], "estimated")
        )
    return options


def plan_trip(
    db: Database, http: httpx.Client, settings: Settings, llm: LLMService, trip: TripDetails,
    keep: list[list[dict]] | None = None,
    excluded: set[str] = frozenset(),
    skipped_hotels: set[str] = frozenset(),
) -> dict:
    """keep fixes the places of each day, as when an existing plan is edited."""
    days = (trip.end_date - trip.start_date).days + 1 if trip.end_date else trip.duration_days
    end_date = trip.start_date + timedelta(days=days - 1)
    try:
        home = geocode(db, http, settings, trip.source)
        town = geocode(db, http, settings, trip.destination)
    except ServiceError:
        raise PlanError("Location search is unavailable. Try again.") from None
    if not home or not town:
        missing = trip.source if not home else trip.destination
        raise PlanError(f"Could not find '{missing}' in India")
    # About 10 km: the same town, so there is no journey to plan.
    if abs(home["lat"] - town["lat"]) < 0.09 and abs(home["lon"] - town["lon"]) < 0.09:
        raise PlanError("The start and destination are the same place. Pick a different destination.")

    warnings: list[str] = []
    try:
        found = places.attractions(db, http, settings, town["lat"], town["lon"])
    except ServiceError:
        raise PlanError("Place search is unavailable. Try again.") from None
    try:
        nearby = places.hotels(db, http, settings, town["lat"], town["lon"])
        hotels = ([h for h in nearby if h["name"] not in skipped_hotels] or nearby)[:3]
    except ServiceError:
        hotels = []
    stay = hotels[0] if hotels else town
    home_point = (stay["lat"], stay["lon"])
    if keep is None:
        found = [p for p in found if p["name"] not in excluded]
        ranked = rank_places(db, llm, trip.destination, trip.category, found) if found else None
        chosen = route_optimizer.shortlist(
            ranked or found,
            trip.category,
            days * route_optimizer.PLACES_PER_DAY,
            ranked_already=ranked is not None,
        )
        points = [home_point, *((p["lat"], p["lon"]) for p in chosen)]
        times = _road_times(db, http, settings, points)
        plan, day_warnings = route_optimizer.split_days(chosen, times, days)
    else:
        chosen = [p for day in keep for p in day]
        points = [home_point, *((p["lat"], p["lon"]) for p in chosen)]
        times = _road_times(db, http, settings, points)
        plan, day_warnings, row = [], [], 1
        for number, day in enumerate(keep, start=1):
            summary = route_optimizer.day_summary(day, list(range(row, row + len(day))), times)
            row += len(day)
            plan.append(summary)
            if summary["travel_minutes"] > route_optimizer.MAX_DAY_MINUTES:
                day_warnings.append(f"Day {number} now has a lot of time on the road.")
    warnings += day_warnings
    if keep is None and any(not day["places"] for day in plan):
        warnings.append("Some days are left free because there are not enough places to fill them.")

    try:
        forecast = {
            d["date"]: d
            for d in weather.forecast(db, http, town["lat"], town["lon"], trip.start_date, end_date)
        }
    except ServiceError:
        forecast = {}
    for number, day in enumerate(plan):
        when = (trip.start_date + timedelta(days=number)).isoformat()
        day |= {"day": number + 1, "date": when, "weather": forecast.get(when)}
        if (forecast.get(when) or {}).get("rain_chance", 0) and forecast[when]["rain_chance"] >= 60:
            warnings.append(f"Day {number + 1}: {forecast[when]['rain_chance']}% chance of rain.")

    ways = {
        "outbound": ((trip.source, trip.destination), home, town, trip.start_date),
        "return": ((trip.destination, trip.source), town, home, end_date),
    }
    transport = {}
    for label, (names, a, b, when) in ways.items():
        options = _journeys(db, http, settings, llm, names, a, b, when)
        for option in options:
            hour = _hour(option["departure"])
            option["good_time"] = int(hour in GOOD_HOURS[label]) if hour is not None else 0
        transport[label] = transport_ranker.rank(options, trip.priority, trip.travel_mode)
        best = transport[label][0]
        if trip.travel_mode not in (None, "any", best["mode"]):
            warnings.append(f"No direct {trip.travel_mode} for the {label} journey.")
        if best["mode"] == "road":
            warnings.append(f"No direct service for the {label} journey; its cost is a rough estimate.")

    out = transport["outbound"][0]
    if (leaves := _hour(out["departure"])) is not None:
        arrives = leaves + out["duration_minutes"] / 60
        if 13 <= arrives < 24:
            warnings.append(
                f"You would arrive around {int(arrives):02d}:00 on Day 1, so keep that day light "
                "or travel the evening before."
            )

    tier = trip.stay_tier or ("budget" if trip.priority == "budget" else "comfort")

    def cost(level: str) -> dict:
        return budget_calculator.calculate(
            budget=trip.budget_inr,
            members=trip.members,
            days=days,
            tier=level,
            fare_per_person=sum(transport[way][0]["price_inr"] for way in ways),
            places=sum(len(day["places"]) for day in plan),
            local_km=sum(day["travel_km"] for day in plan),
            couple=trip.category == "honeymoon" and trip.members == 2,
        )

    budget = cost(tier)
    if budget["over_budget"] and not trip.stay_tier and tier != "budget":
        budget = cost("budget")
        warnings.append("Planned with budget stay and food to get closer to your budget.")
    if budget["over_budget"]:
        warnings.append(f"This plan is about Rs {-budget['remaining']:,} over your budget.")

    return {
        "destination": town,
        "days": plan,
        "hotels": hotels,
        "transport": transport,
        "budget": budget,
        "feasibility_warnings": warnings,
        "note": "Costs are estimates for planning. Confirm prices and timings before booking.",
    }
