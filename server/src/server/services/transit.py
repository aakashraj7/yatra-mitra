"""Search the stored train and bus timetables. No outside calls."""

from datetime import date, timedelta

from pymongo.database import Database

RADII_KM = (20, 35)  # Widen once if a town has no station or stand close by.
EARTH_KM = 6378.1
Place = tuple[float, float]


def _nearby(db: Database, collection: str, place: Place, radius_km: int) -> dict[str, str]:
    lat, lon = place
    area = {"$geoWithin": {"$centerSphere": [[lon, lat], radius_km / EARTH_KM]}}
    return {s["_id"]: s["name"] for s in db[collection].find({"loc": area})}


def _ride(stops: list[dict], key: str, start: dict, end: dict) -> tuple[dict, dict] | None:
    """The last stop near the source before the first stop near the destination."""
    board = None
    for stop in stops:
        if stop[key] in end and board:
            return board, stop
        if stop[key] in start:
            board = stop
    return None


def _clock(total_minutes: int) -> str:
    return f"{total_minutes // 60 % 24:02d}:{total_minutes % 60:02d}"


def trains(db: Database, source: Place, destination: Place, day: date) -> list[dict]:
    for radius in RADII_KM:
        start = _nearby(db, "stations", source, radius)
        end = _nearby(db, "stations", destination, radius)
        for code in start.keys() & end.keys():
            del start[code], end[code]
        query = {
            "$and": [{"stops.code": {"$in": list(start)}}, {"stops.code": {"$in": list(end)}}]
        }
        found = []
        for train in db.trains.find(query):
            ride = _ride(train["stops"], "code", start, end)
            if not ride:
                continue
            board, leave = ride
            if board["dep"] is None or leave["arr"] is None:
                continue
            # Running days refer to the day the train leaves its first station.
            if (day - timedelta(days=board["day"] - 1)).weekday() not in train["days"]:
                continue
            duration = (leave["day"] - board["day"]) * 1440 + leave["arr"] - board["dep"]
            found.append(
                {
                    "number": train["_id"],
                    "name": train["name"],
                    "from_station": {"code": board["code"], "name": start[board["code"]]},
                    "to_station": {"code": leave["code"], "name": end[leave["code"]]},
                    "departure": _clock(board["dep"]),
                    "arrival": _clock(leave["arr"]),
                    "duration_minutes": duration,
                    "source": "train_dataset",
                }
            )
        if found:
            return sorted(found, key=lambda t: t["duration_minutes"])[:15]
    return []


def _runs(trip: dict, service_day: date) -> bool:
    stamp = service_day.strftime("%Y%m%d")
    if stamp in trip["removed"]:
        return False
    if stamp in trip["added"]:
        return True
    return service_day.weekday() in trip["days"] and trip["start"] <= stamp <= trip["end"]


def buses(
    db: Database, source: Place, destination: Place, day: date, limit: int | None = 20
) -> list[dict]:
    for radius in RADII_KM:
        start = _nearby(db, "bus_stops", source, radius)
        end = _nearby(db, "bus_stops", destination, radius)
        for stop in start.keys() & end.keys():
            del start[stop], end[stop]
        query = {"$and": [{"stops.id": {"$in": list(start)}}, {"stops.id": {"$in": list(end)}}]}
        found = {}
        for trip in db.bus_timetables.find(query):
            ride = _ride(trip["stops"], "id", start, end)
            # A stop timed past 24:00 belongs to a trip that started the day before.
            if not ride or not _runs(trip, day - timedelta(days=ride[0]["t"] // 1440)):
                continue
            board, leave = ride
            found[trip["operator"], board["t"], leave["t"]] = {
                "operator": trip["operator"],
                "route": trip["route"],
                "from_stop": board["n"],
                "to_stop": leave["n"],
                "departure": _clock(board["t"]),
                "arrival": _clock(leave["t"]),
                "duration_minutes": leave["t"] - board["t"],
                "source": "bus_timetable",
            }
        if found:
            return sorted(found.values(), key=lambda b: b["departure"])[:limit]
    return []
