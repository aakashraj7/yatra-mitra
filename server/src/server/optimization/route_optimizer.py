"""Choose places and split them into days using road times."""

import difflib

MAX_LEG_MINUTES = 90  # Longer than this between two sights: not the same day.
MAX_DAY_MINUTES = 210  # Total driving in one day, from the stay and back.
PLACES_PER_DAY = 3
MAX_ONE_WAY_MINUTES = 150  # Farther than this from the stay is not a day trip.
SIGHT_WORDS = ("sights", "museum", "zoo", "theme_park", "park", "peak", "place_of_worship")
FAVOURITES = {
    "family": ("park", "zoo", "museum", "theme_park"),
    "honeymoon": ("park", "peak", "viewpoint"),
    "friends": ("theme_park", "peak", "viewpoint"),
    "adventure": ("peak", "natural", "theme_park"),
    "educational": ("museum", "heritage", "archaeological", "zoo"),
}


def _has(place: dict, words: tuple[str, ...]) -> bool:
    return any(word in category for category in place["categories"] for word in words)


def _same_sight(a: dict, b: dict) -> bool:
    """One sight mapped twice under slightly different names, close together."""
    if abs(a["lat"] - b["lat"]) > 0.015 or abs(a["lon"] - b["lon"]) > 0.015:
        return False
    first = max(a["name"].lower().split(), key=len)
    return any(
        difflib.SequenceMatcher(None, first, word).ratio() > 0.8 for word in b["name"].lower().split()
    )


def shortlist(
    places: list[dict], category: str | None, limit: int, ranked_already: bool = False
) -> list[dict]:
    """Best places first. Without an AI ranking, unknown places only tagged "attraction"
    are dropped and the rest are ordered here."""
    useful = [p for p in places if p["notable"] or _has(p, SIGHT_WORDS)]
    favourite = FAVOURITES.get(category or "", ())
    ranked = sorted(
        enumerate(useful),
        key=lambda item: -(2 * item[1]["notable"] + _has(item[1], favourite) - item[0] / 100),
    )
    if ranked_already:
        ranked = list(enumerate(places))
    chosen: list[dict] = []
    for _, place in ranked:
        if len(chosen) < limit and not any(_same_sight(place, other) for other in chosen):
            chosen.append(place)
    return chosen


def split_days(places: list[dict], times: list[list[dict]], days: int) -> tuple[list[dict], list[str]]:
    """times[0] is the stay; places[i] is row i + 1. Returns the days and any warnings."""

    def minutes(a: int, b: int) -> int:
        return times[a][b]["minutes"]

    plan: list[list[int]] = []
    warnings: list[str] = []
    remaining = []
    for i in range(1, len(places) + 1):
        if minutes(0, i) <= MAX_ONE_WAY_MINUTES:
            remaining.append(i)
        else:
            warnings.append(
                f"Left out {places[i - 1]['name']}: about {minutes(0, i)} minutes each way, "
                "too far for a day trip."
            )
    while remaining and len(plan) < days:
        route = [remaining.pop(0)]
        if 2 * minutes(0, route[0]) > MAX_DAY_MINUTES:
            warnings.append(
                f"{places[route[0] - 1]['name']} is about {minutes(0, route[0])} minutes each way "
                "from your stay, so it has a day to itself."
            )
        while len(route) < PLACES_PER_DAY:
            driven = sum(minutes(a, b) for a, b in zip([0, *route], route))
            fits = [
                p
                for p in remaining
                if all(minutes(q, p) <= MAX_LEG_MINUTES for q in route)
                and driven + minutes(route[-1], p) + minutes(p, 0) <= MAX_DAY_MINUTES
            ]
            if not fits:
                break
            nearest = min(fits, key=lambda p: minutes(route[-1], p))
            remaining.remove(nearest)
            route.append(nearest)
        plan.append(route)

    far = [
        (minutes(a, b), a, b)
        for n, day in enumerate(plan)
        for later in plan[n + 1 :]
        for a in day
        for b in later
        if minutes(a, b) > MAX_LEG_MINUTES
    ]
    for length, a, b in sorted(far, reverse=True)[:3]:
        warnings.append(
            f"{places[a - 1]['name']} and {places[b - 1]['name']} are about {length} minutes "
            "apart by road, so they are on different days."
        )

    result = [day_summary([places[i - 1] for i in route], route, times) for route in plan]
    result += [day_summary([], [], times) for _ in range(days - len(result))]
    return result, warnings


def day_summary(places: list[dict], rows: list[int], times: list[list[dict]]) -> dict:
    """One day: from the stay through the matrix rows given, and back."""
    legs = list(zip([0, *rows], [*rows, 0])) if rows else []
    return {
        "places": places,
        "travel_minutes": sum(times[a][b]["minutes"] for a, b in legs),
        "travel_km": round(sum(times[a][b]["km"] for a, b in legs), 1),
        "times_estimated": any(times[a][b]["source"] == "estimated" for a, b in legs),
    }
