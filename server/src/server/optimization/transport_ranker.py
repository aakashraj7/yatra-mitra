"""Score = w1 cost + w2 time + w3 comfort + w4 preference."""

WEIGHTS = {
    "budget": (0.6, 0.15, 0.1, 0.15),
    "comfort": (0.1, 0.35, 0.4, 0.15),
    "balanced": (0.25, 0.25, 0.25, 0.25),
}


def rank(options: list[dict], priority: str | None, mode: str | None) -> list[dict]:
    """The best option of each mode, best first."""
    if not options:
        return []
    cost, time, comfort, preference = WEIGHTS[priority or "balanced"]
    cheapest = min(o["price_inr"] for o in options)
    quickest = min(o["duration_minutes"] for o in options)

    def score(option: dict) -> float:
        return round(
            cost * cheapest / option["price_inr"]
            + time * quickest / option["duration_minutes"]
            + comfort * option["comfort"]
            + preference * (1.0 if mode in (None, "any", option["mode"]) else 0.0)
            + 0.1 * option.get("good_time", 0),
            3,
        )

    best: dict[str, dict] = {}
    for option in sorted(options, key=score, reverse=True):
        best.setdefault(option["mode"], {**option, "score": score(option)})
    # A mode the traveller asked for wins whenever it is available.
    return sorted(best.values(), key=lambda o: (o["mode"] != mode, -o["score"]))
