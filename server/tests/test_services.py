import uuid
from datetime import date, timedelta

import httpx
import pytest
from pydantic import SecretStr
from pymongo import MongoClient

from server.config import Settings
from server.services import fares, flights, places, routing
from server.services.base import ServiceError, fetch_json
from server.services.cache import cached, put_cached
from server.services.geocoding import geocode

SETTINGS = Settings(
    _env_file=None, jwt_secret_key="x" * 32, tomtom_api_key="t", geoapify_api_key="g"
)
POINTS = [(12.23, 79.07), (12.58, 78.83)]


@pytest.fixture
def db():
    name = f"yatra_mitra_test_{uuid.uuid4().hex[:8]}"
    with MongoClient("mongodb://localhost:27017", tz_aware=True) as client:
        yield client[name]
        client.drop_database(name)


def http(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_cache_reuses_expires_and_skips_empty(db):
    calls = []

    def fetch():
        calls.append(1)
        return ["x"]

    for _ in range(2):
        assert cached(db, "search_logs", "k", timedelta(hours=1), fetch) == ["x"]
    assert len(calls) == 1
    put_cached(db, "search_logs", "k", ["old"], timedelta(seconds=-1))
    assert cached(db, "search_logs", "k", timedelta(hours=1), fetch) == ["x"]
    cached(db, "search_logs", "empty", None, lambda: [])
    assert db.search_logs.count_documents({"_id": "empty"}) == 0


def test_geocode_shares_one_entry_for_similar_names(db):
    calls = []

    def handler(request):
        calls.append(request)
        return httpx.Response(200, json=[{"lat": "11.4", "lon": "76.7", "display_name": "Ooty", "category": "place"}])

    client = http(handler)
    for name in ("Ooty", "  ooty ", "OOTY"):
        assert geocode(db, client, SETTINGS, name)["lat"] == 11.4
    assert len(calls) == 1


def test_travel_times_are_saved(db):
    calls = []

    def handler(request):
        calls.append(request)
        summary = {"travelTimeInSeconds": 6600, "lengthInMeters": 72000}
        cells = [
            {"originIndex": i, "destinationIndex": j, "routeSummary": summary}
            for i in range(2)
            for j in range(2)
        ]
        return httpx.Response(200, json={"data": cells})

    client = http(handler)
    for _ in range(2):
        times = routing.travel_times(db, client, SETTINGS, POINTS)
        assert times[0][1] == {"minutes": 110, "km": 72.0, "source": "tomtom"}
        assert times[0][0]["minutes"] == 0
    assert len(calls) == 1


def test_travel_times_fall_back_to_a_labelled_estimate(db):
    times = routing.travel_times(db, http(lambda r: httpx.Response(500)), SETTINGS, POINTS)
    assert times[0][1]["source"] == "estimated" and times[0][1]["minutes"] > 0
    assert db.travel_times.count_documents({}) == 0


def test_places_are_filtered_and_ranked():
    found = [
        {"name": "Small shrine", "lat": 1, "lon": 1, "categories": []},
        {"name": "Deer", "lat": 1, "lon": 1, "categories": ["tourism.attraction.artwork"]},
        {"name": None, "lat": 1, "lon": 1, "categories": []},
        {"name": "Big temple", "lat": 1, "lon": 1, "datasource": {"raw": {"wikidata": "Q1"}}},
        {"name": "big temple", "lat": 1, "lon": 1},
    ]
    assert [p["name"] for p in places.clean(found, 10)] == ["Big temple", "Small shrine"]


def test_errors_do_not_leak_keys(db):
    with pytest.raises(ServiceError) as error:
        places.attractions(db, http(lambda r: httpx.Response(401)), SETTINGS, 1.0, 1.0)
    assert "apiKey" not in str(error.value)


def test_geocode_prefers_the_town_over_the_district(db):
    found = [
        {"lat": "12.6", "lon": "79.1", "display_name": "District", "category": "boundary", "addresstype": "state_district"},
        {"lat": "12.2", "lon": "79.0", "display_name": "Town", "category": "boundary", "addresstype": "city"},
    ]
    client = http(lambda r: httpx.Response(200, json=found))
    assert geocode(db, client, SETTINGS, "Tiruvannamalai")["name"] == "Town"


def test_a_big_airport_beats_a_slightly_closer_small_one(db):
    rows = [
        {"code": c, "city_code": c, "name": n, "lat": lat, "lon": 77.2}
        for c, n, lat in [("HDO", "Hindon Airport", 28.70), ("DEL", "X International", 28.55)]
    ]
    put_cached(db, "search_logs", "airports:IN", rows, None)
    assert flights.nearest_airport(db, None, 28.65, 77.2)["code"] == "DEL"


def test_serpapi_is_used_only_when_travelpayouts_has_nothing(db):
    calls = []
    leg = {"airline": "IndiGo", "departure_airport": {"time": "2027-01-10 06:00"}}

    def handler(request):
        calls.append(request.url.host)
        if request.url.host == "serpapi.com":
            return httpx.Response(200, json={"best_flights": [{"price": 4346, "flights": [leg]}]})
        return httpx.Response(200, json={"data": []})

    settings = SETTINGS.model_copy(
        update={"travelpayouts_api_token": SecretStr("a"), "serpapi_api_key": SecretStr("b")}
    )
    for _ in range(2):
        found = flights.fares(db, http(handler), settings, "CJB", "GOI", date(2027, 1, 10))
        assert found[0]["source"] == "serpapi_google_flights"
    assert calls.count("serpapi.com") == 1


def test_geocode_keeps_the_best_known_place(db):
    found = [
        {"lat": "21.6", "lon": "87.5", "display_name": "Beach", "category": "railway", "addresstype": "railway"},
        {"lat": "22.7", "lon": "88.5", "display_name": "Village", "category": "boundary", "addresstype": "town"},
    ]
    client = http(lambda r: httpx.Response(200, json=found))
    assert geocode(db, client, SETTINGS, "Digha")["name"] == "Beach"


class FakeLlm:
    def __init__(self, **reply):
        self.reply = reply

    def generate_json(self, system, user, schema):
        return schema(**self.reply), "fake"


@pytest.mark.parametrize(
    ("reply", "source"),
    [
        ({"min_inr": 180, "max_inr": 250, "result": 1}, "web_search"),
        ({"min_inr": 99, "max_inr": 99, "result": 1}, "estimated"),  # not on the page
        ({}, "estimated"),
        ({"min_inr": 4124, "max_inr": 4124, "result": 1}, "estimated"),  # too dear for 200 km
    ],
)
def test_bus_fare_must_be_written_on_the_page(db, reply, source):
    page = {"url": "https://example.com", "content": "Fares from Rs 180 to Rs 250, tour 4124"}
    client = http(lambda r: httpx.Response(200, json={"results": [page]}))
    settings = SETTINGS.model_copy(update={"tavily_api_key": SecretStr("t")})
    fare = fares.bus_fare(db, client, settings, FakeLlm(**reply), "A", "B", 200)
    assert fare["source"] == source


def test_train_fare_class_follows_the_train_type():
    assert fares.train_fare(500, "Vaigai SF Exp")["class"] == "SL"
    assert fares.train_fare(500, "Mysuru Shatabdi Express")["class"] == "CC"
    assert fares.train_fare(500, "Delhi Rajdhani")["source"] == "estimated"


def test_foreign_cities_and_shops_are_not_destinations(db):
    def handler(request):
        return httpx.Response(200, json=[{"lat": "1", "lon": "1", "display_name": "Shop", "category": "shop"}])

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        quiet = Settings(_env_file=None, jwt_secret="x" * 32, geoapify_api_key="")
        assert geocode(db, http, quiet, "Paris") is None
        assert geocode(db, http, quiet, "Some Shop Name") is None


def test_a_timeout_is_retried_but_a_refused_key_is_not():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        if request.url.path == "/refused":
            return httpx.Response(401)
        if len(calls) == 1:
            raise httpx.ReadTimeout("slow", request=request)
        return httpx.Response(200, json={"ok": True})

    with httpx.Client(transport=httpx.MockTransport(handler)) as http:
        assert fetch_json(http, "x", "GET", "https://a.test/slow", retries=2) == {"ok": True}
        with pytest.raises(ServiceError):
            fetch_json(http, "x", "GET", "https://a.test/refused", retries=2)
    assert calls == ["/slow", "/slow", "/refused"]
