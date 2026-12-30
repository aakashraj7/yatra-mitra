from datetime import date

import pytest

from server.optimization import editor
from server.optimization.editor import Edit

TODAY = date(2027, 1, 1)


def place(name, at=1.0):
    return {"name": name, "lat": at, "lon": at, "categories": [], "notable": True}


def saved():
    return {
        "trip": {"destination": "Town", "start_date": "2027-01-08", "members": 2,
                 "budget_inr": 20000, "duration_days": 2},
        "plan": {
            "destination": {"lat": 1.0, "lon": 1.0},
            "days": [{"day": 1, "places": [place("Fort"), place("Lake")]},
                     {"day": 2, "places": [place("Temple")]}],
            "budget": {"tier": "comfort", "total": 9000},
            "hotels": [{"name": "Inn"}],
            "transport": {"outbound": [{"mode": "train"}]},
        },
    }


@pytest.fixture
def edit_with(monkeypatch):
    calls = {}

    def fake_plan(*args, **kwargs):
        calls.update(kwargs, trip=args[4])
        plan = saved()["plan"]
        plan["budget"]["total"] = 7000
        return plan

    monkeypatch.setattr(editor, "plan_trip", fake_plan)
    monkeypatch.setattr(editor.places, "attractions", lambda *a: [place("Museum", 2.0)])

    def run(edit, message="cheaper hotel; add the museum, fort and moon base"):
        monkeypatch.setattr(editor, "read_request", lambda *a: edit)
        return (*editor.apply_edit(None, None, None, None, saved(), message, TODAY), calls)

    return run


def test_removing_a_place_leaves_the_other_days_alone(edit_with):
    changes, reply, calls = edit_with(Edit(remove_places=["lake"]))
    assert [[p["name"] for p in d] for d in calls["keep"]] == [["Fort"], ["Temple"]]
    assert changes["excluded_places"] == ["Lake"]
    assert "removed Lake" in reply and "Rs 9,000 to Rs 7,000" in reply


def test_cheaper_stay_drops_one_level_and_adding_uses_the_lightest_day(edit_with):
    _, _, calls = edit_with(Edit(stay="cheaper", add_places=["Museum"]))
    assert calls["trip"].stay_tier == "budget"
    assert [p["name"] for p in calls["keep"][1]] == ["Temple", "Museum"]


def test_nothing_is_saved_for_made_up_places_or_unclear_requests(edit_with):
    changes, reply, calls = edit_with(Edit(add_places=["Moon Base"]))
    assert changes is None and "could not find Moon Base" in reply and not calls


def test_an_extra_day_leaves_existing_days_alone(edit_with, monkeypatch):
    monkeypatch.setattr(editor, "rank_places", lambda *a: None)
    _, _, calls = edit_with(Edit(duration_days=3, add_places=["Fort"]), "add one more day and the fort")
    assert [[p["name"] for p in d] for d in calls["keep"]] == [["Fort", "Lake"], ["Temple"], ["Museum"]]


def test_loose_model_replies_are_accepted():
    edit = Edit.model_validate({"travel_mode": "Bus", "stay": "null", "remove_places": None})
    assert (edit.travel_mode, edit.stay, edit.remove_places) == ("bus", None, [])
    assert Edit.model_validate({"travel_mode": "take the train"}).travel_mode == "train"
    museum = {"gandhi memorial museum": place("Gandhi Memorial Museum")}
    assert editor.find_place("Gandhi museum", museum)["name"] == "Gandhi Memorial Museum"


def test_changes_nobody_asked_for_are_ignored():
    edit = Edit(duration_days=3, stay="other", add_places=["Eagle Park", "Arch"])
    checked = editor.only_what_was_asked(edit, "add one more day")
    assert (checked.add_places, checked.stay, checked.duration_days) == ([], None, 3)


def test_numbers_and_unasked_changes_are_handled_in_code():
    check = editor.only_what_was_asked
    assert check(Edit(travel_mode="any"), "make budget 0").model_dump(exclude_defaults=True) == {"budget_inr": 0}
    assert check(Edit(), "we are 500 people").members == 500
    assert check(Edit(duration_days=1), "remove the last place on day 2").duration_days is None
    assert check(Edit(duration_days=3), "add one more day").duration_days == 3


def test_remove_all_takes_every_place_or_one_day():
    days = saved()["plan"]["days"]
    assert editor.places_to_remove(Edit(), "remove all places", days) == (["Fort", "Lake", "Temple"], None)
    assert editor.places_to_remove(Edit(), "clear everything on day 2", days)[0] == ["Temple"]
    names, note = editor.places_to_remove(Edit(remove_places=list("abcdefg")), "drop these", days)
    assert len(names) == 5 and "at most 5" in note
