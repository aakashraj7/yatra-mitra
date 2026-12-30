"""Turn the train dataset and the GTFS bus feeds into MongoDB documents."""

import csv
import io
import json
import zipfile
from collections import defaultdict
from pathlib import Path

from pymongo import GEOSPHERE
from pymongo.database import Database

WEEKDAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
TRAIN_DAYS = ("MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN")


def minutes(clock: str | None) -> int | None:
    """"26:15:00" is 02:15 the next day, so hours can pass 24."""
    if not clock:
        return None
    hours, mins = clock.split(":")[:2]
    return int(hours) * 60 + int(mins)


def point(lat, lon) -> dict | None:
    """A GeoJSON point, or None for the missing and junk coordinates in the data."""
    try:
        lat, lon = float(lat), float(lon)
    except (TypeError, ValueError):
        return None
    if not (6 <= lat <= 38 and 68 <= lon <= 98):
        return None
    return {"type": "Point", "coordinates": [lon, lat]}


def train_document(train: dict) -> dict:
    # A stop with the same arrival and departure time is one the train only passes.
    stops = [
        {
            "code": s["stationCode"],
            "arr": minutes(s["arrivalTime"]),
            "dep": minutes(s["departureTime"]),
            "day": s["journeyDay"],
            "km": s["distance"],
        }
        for s in train["completeOrderedRoute"]
        if s["arrivalTime"] != s["departureTime"]
    ]
    return {
        "_id": train["trainNumber"],
        "name": train["trainName"],
        "type": train["type"],
        "days": [i for i, day in enumerate(TRAIN_DAYS) if train["runningDays"].get(day)],
        "stops": stops,
    }


def import_trains(db: Database, folder: Path) -> None:
    stations = []
    for s in json.loads((folder / "stations.json").read_text(encoding="utf-8")):
        where = s.get("coordinates") or {}
        if loc := point(where.get("latitude"), where.get("longitude")):
            stations.append({"_id": s["code"], "name": s["name"], "loc": loc})
    trains = json.loads((folder / "trains.json").read_text(encoding="utf-8"))
    db.stations.drop()
    db.trains.drop()
    db.stations.insert_many(stations)
    db.stations.create_index([("loc", GEOSPHERE)])
    db.trains.insert_many([train_document(t) for t in trains])
    db.trains.create_index("stops.code")


def read_feed(path: Path, feed: str) -> tuple[list[dict], list[dict]]:
    """Return (stops, trips) from one GTFS zip file."""
    with zipfile.ZipFile(path) as archive:

        def rows(name: str) -> list[dict]:
            if name not in archive.namelist():
                return []
            with archive.open(name) as raw:
                return list(csv.DictReader(io.TextIOWrapper(raw, encoding="utf-8-sig")))

        names, stops = {}, []
        for s in rows("stops.txt"):
            names[s["stop_id"]] = s["stop_name"]
            if loc := point(s.get("stop_lat"), s.get("stop_lon")):
                stops.append({"_id": f"{feed}:{s['stop_id']}", "name": s["stop_name"], "loc": loc})

        agencies = {a.get("agency_id"): a["agency_name"] for a in rows("agency.txt")}
        routes = {r["route_id"]: r for r in rows("routes.txt")}
        calendar = {c["service_id"]: c for c in rows("calendar.txt")}
        added, removed = defaultdict(list), defaultdict(list)
        for d in rows("calendar_dates.txt"):
            (added if d["exception_type"] == "1" else removed)[d["service_id"]].append(d["date"])

        times = defaultdict(list)
        for r in rows("stop_times.txt"):
            clock = minutes(r.get("departure_time") or r.get("arrival_time"))
            if clock is not None:
                times[r["trip_id"]].append((int(r["stop_sequence"]), r["stop_id"], clock))

        trips = []
        for t in rows("trips.txt"):
            route = routes.get(t["route_id"], {})
            service = t["service_id"]
            week = calendar.get(service, {})
            agency = agencies.get(route.get("agency_id")) or next(iter(agencies.values()), feed)
            trips.append(
                {
                    "_id": f"{feed}:{t['trip_id']}",
                    "operator": agency,
                    "route": route.get("route_long_name") or route.get("route_short_name") or "",
                    "days": [i for i, day in enumerate(WEEKDAYS) if week.get(day) == "1"],
                    "start": week.get("start_date", ""),
                    "end": week.get("end_date", ""),
                    "added": added.get(service, []),
                    "removed": removed.get(service, []),
                    "stops": [
                        {"id": f"{feed}:{stop}", "n": names.get(stop, ""), "t": clock}
                        for _, stop, clock in sorted(times[t["trip_id"]])
                    ],
                }
            )
    return stops, trips


def import_buses(db: Database, folder: Path) -> None:
    db.bus_stops.drop()
    db.bus_timetables.drop()
    for path in sorted(folder.glob("bus_*.zip")):
        stops, trips = read_feed(path, path.stem.removeprefix("bus_"))
        if stops:
            db.bus_stops.insert_many(stops)
        if trips:
            db.bus_timetables.insert_many(trips)
        print(f"{path.name}: {len(stops)} stops, {len(trips)} trips")
    db.bus_stops.create_index([("loc", GEOSPHERE)])
    db.bus_timetables.create_index("stops.id")
