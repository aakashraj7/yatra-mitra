import uuid
import zipfile
from datetime import date

import pytest
from pymongo import MongoClient

from server.services import transit
from server.services.timetable_import import import_buses, train_document

A, B = (11.0, 77.0), (12.0, 78.0)
FRIDAY = date(2027, 1, 8)


@pytest.fixture
def db():
    name = f"yatra_mitra_test_{uuid.uuid4().hex[:8]}"
    with MongoClient("mongodb://localhost:27017") as client:
        yield client[name]
        client.drop_database(name)


def stop(code, arr, dep, day=1):
    return {
        "stationCode": code,
        "arrivalTime": arr,
        "departureTime": dep,
        "journeyDay": day,
        "distance": 0,
    }


def test_trains_skip_passing_points_and_follow_the_running_day(db):
    db.stations.insert_many(
        [
            {"_id": c, "name": c, "loc": {"type": "Point", "coordinates": [lon, lat]}}
            for c, (lat, lon) in (("AAA", A), ("BBB", B))
        ]
    )
    db.stations.create_index([("loc", "2dsphere")])
    route = [
        stop("XXX", None, None),
        stop("AAA", None, "23:00:00"),
        stop("BBB", "05:30:00", None, 2),
    ]
    db.trains.insert_one(
        train_document(
            {
                "trainNumber": "1",
                "trainName": "Night",
                "type": "Exp",
                "runningDays": {"FRI": True},
                "completeOrderedRoute": route,
            }
        )
    )
    assert len(db.trains.find_one()["stops"]) == 2
    found = transit.trains(db, A, B, FRIDAY)
    assert found[0]["duration_minutes"] == 390
    assert transit.trains(db, B, A, FRIDAY) == []
    assert transit.trains(db, A, B, date(2027, 1, 9)) == []


def test_buses_from_a_feed(db, tmp_path):
    files = {
        "agency.txt": "agency_id,agency_name\n1,State Bus\n",
        "stops.txt": "stop_id,stop_name,stop_lat,stop_lon\na,Town,11,77\nb,City,12,78\n",
        "routes.txt": "route_id,agency_id,route_long_name\nr,1,Town - City\n",
        "trips.txt": "route_id,service_id,trip_id\nr,s,t\n",
        "calendar.txt": "service_id,monday,tuesday,wednesday,thursday,friday,saturday,sunday,"
        "start_date,end_date\ns,0,0,0,0,1,0,0,20261101,20270531\n",
        "stop_times.txt": "trip_id,stop_sequence,stop_id,departure_time\n"
        "t,1,a,26:00:00\nt,2,b,29:30:00\n",
    }
    with zipfile.ZipFile(tmp_path / "bus_test.zip", "w") as archive:
        for name, text in files.items():
            archive.writestr(name, text)
    import_buses(db, tmp_path)
    # 26:00 on Friday's service is 02:00 on Saturday.
    found = transit.buses(db, A, B, date(2027, 1, 9))
    assert (found[0]["departure"], found[0]["duration_minutes"]) == ("02:00", 210)
    assert transit.buses(db, A, B, FRIDAY) == []
