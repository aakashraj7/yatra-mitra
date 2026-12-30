"""All money arithmetic. Every rate here is a rough planning estimate."""

from math import ceil

ROOM_PER_NIGHT = {"budget": 1000, "comfort": 2500, "luxury": 6000}
FOOD_PER_DAY = {"budget": 350, "comfort": 600, "luxury": 1200}
ENTRY_PER_PLACE = 100
CAB_PER_KM = 15
CAB_SEATS = 4
MISC_SHARE = 0.05


def calculate(
    *,
    budget: int,
    members: int,
    days: int,
    tier: str,
    fare_per_person: int,
    places: int,
    local_km: float,
    couple: bool,
) -> dict:
    rooms = 1 if couple else ceil(members / 2)
    breakdown = {
        "transport": fare_per_person * members,
        "stay": ROOM_PER_NIGHT[tier] * rooms * (days - 1),
        "food": FOOD_PER_DAY[tier] * members * days,
        "entry": ENTRY_PER_PLACE * places * members,
        "local_transit": round(CAB_PER_KM * local_km * ceil(members / CAB_SEATS)),
    }
    breakdown["misc"] = round(sum(breakdown.values()) * MISC_SHARE)
    total = sum(breakdown.values())
    return {
        "tier": tier,
        "breakdown": breakdown,
        "total": total,
        "per_person": round(total / members),
        "per_day": round(total / days),
        "remaining": budget - total,
        "over_budget": total > budget,
    }
