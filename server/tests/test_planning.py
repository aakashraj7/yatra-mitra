from server.ai.llm_service import LLMError
from server.optimization import budget_calculator, route_optimizer, transport_ranker
from server.optimization.place_ranker import rank_places


def place(name, lat, notable=True, categories=("tourism.sights",)):
    return {"name": name, "lat": lat, "lon": 79.0, "notable": notable, "categories": list(categories)}


def matrix(minutes):
    return [[{"minutes": m, "km": m / 2, "source": "tomtom"} for m in row] for row in minutes]


def test_shortlist_drops_oddities_and_double_entries():
    found = [
        place("Arulmigu Arunachaleswarar Temple", 12.232),
        place("Arunachaleshwar", 12.242),
        place("Jackie The Dog", 12.30, False, ("tourism.attraction",)),
        place("Gingee Fort", 12.40),
    ]
    names = [p["name"] for p in route_optimizer.shortlist(found, None, 5)]
    assert names == ["Arulmigu Arunachaleswarar Temple", "Gingee Fort"]


def test_far_places_go_on_different_days():
    places = [place("Temple", 1), place("Hills", 2), place("Ashram", 3)]
    times = matrix([[0, 10, 100, 10], [10, 0, 150, 5], [100, 150, 0, 140], [10, 5, 140, 0]])
    days, warnings = route_optimizer.split_days(places, times, 2)
    assert [[p["name"] for p in d["places"]] for d in days] == [["Temple", "Ashram"], ["Hills"]]
    assert any("150 minutes apart" in w for w in warnings)


def option(mode, price, minutes, comfort):
    return {"mode": mode, "price_inr": price, "duration_minutes": minutes, "comfort": comfort}


def test_priority_and_preference_change_the_pick():
    options = [option("bus", 300, 600, 0.45), option("flight", 5000, 240, 0.9)]
    assert transport_ranker.rank(options, "budget", None)[0]["mode"] == "bus"
    assert transport_ranker.rank(options, "comfort", None)[0]["mode"] == "flight"
    assert transport_ranker.rank(options, "budget", "flight")[0]["mode"] == "flight"


def test_budget_adds_up():
    result = budget_calculator.calculate(
        budget=10000, members=2, days=3, tier="budget", fare_per_person=600,
        places=4, local_km=100, couple=False,
    )
    assert result["breakdown"]["stay"] == 2000
    assert result["total"] == sum(result["breakdown"].values())
    assert result["remaining"] == 10000 - result["total"]
    assert result["over_budget"] is False


def test_a_morning_departure_wins_between_equals():
    night = option("bus", 300, 300, 0.45) | {"departure": "00:00", "good_time": 0}
    morning = option("bus", 300, 300, 0.45) | {"departure": "07:00", "good_time": 1}
    assert transport_ranker.rank([night, morning], None, None)[0]["departure"] == "07:00"


def test_a_place_too_far_for_a_day_trip_is_left_out():
    places = [place("Near", 1), place("Reserve", 2)]
    times = matrix([[0, 10, 240], [10, 0, 250], [240, 250, 0]])
    days, warnings = route_optimizer.split_days(places, times, 2)
    assert [p["name"] for d in days for p in d["places"]] == ["Near"]
    assert warnings[0].startswith("Left out Reserve")


class FakeLlm:
    def generate_json(self, system, user, schema, tier):
        return schema(order=[2, 99, 2, 1]), "fake"


class DownLlm:
    def generate_json(self, system, user, schema, tier):
        raise LLMError("down")


class NoCache:
    def __getitem__(self, name):
        return self

    def find_one(self, query):
        return None

    def replace_one(self, *args, **kwargs):
        pass


def test_the_llm_can_only_reorder_real_places():
    places = [place("Small shrine", 1), place("Famous lake", 2)]
    picked = rank_places(NoCache(), FakeLlm(), "Town", None, places)
    assert [p["name"] for p in picked] == ["Famous lake", "Small shrine"]
    assert rank_places(NoCache(), DownLlm(), "Town", None, places) is None
