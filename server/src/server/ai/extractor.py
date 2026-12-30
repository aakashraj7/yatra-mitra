import re
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from server.ai.llm_service import LLMService
from server.ai.prompts import nlu_prompt
from server.models.trip import ExtractedTrip, TripDetails

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\d)(?:\+?91[\s-]?)?[6-9]\d{4}[\s-]?\d{5}(?!\d)")


def redact(text: str) -> str:
    """Free LLM tiers may keep inputs, so strip emails and phone numbers first."""
    return PHONE.sub("[phone]", EMAIL.sub("[email]", text))


def today_in_india() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def extract_trip(llm: LLMService, prompt: str, today: date) -> tuple[ExtractedTrip, str]:
    return llm.generate_json(nlu_prompt(today), redact(prompt), ExtractedTrip)


NUMBER_WORDS = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split()
)


def typed_days(prompt: str) -> int | None:
    """A trip length written in the request, such as "2 days" or "three-day"."""
    found = set()
    for match in re.finditer(rf"\b(\d{{1,2}}|{'|'.join(NUMBER_WORDS)})[\s-]*days?\b", prompt, re.I):
        before = prompt[: match.start()].lower().split()
        # "in 5 days" and "5 days later" say when, not how long.
        after = prompt[match.end() :].lower().split()
        if before[-1:] in (["in"], ["after"]) or after[:1] in (["later"], ["from"]) and after[1:2] in (
            [], ["now"], ["today"]
        ):
            continue
        word = match[1].lower()
        found.add(int(word) if word.isdigit() else NUMBER_WORDS.index(word) + 1)
    # Two different lengths ("2 days in Ooty, 3 days in Mysuru") are left to the model.
    return found.pop() if len(found) == 1 else None


def merge(
    known: TripDetails | None, new: TripDetails, today: date, days: int | None = None
) -> TripDetails:
    """New values win. Then fix up dates in code instead of trusting the model."""
    data = known.model_dump() if known else {}
    data |= new.model_dump(exclude_none=True, exclude={"outside_india"})
    trip = TripDetails(**data)

    if trip.start_date and trip.start_date < today:
        # Around New Year a model may write next week's date with this year.
        try:
            later = trip.start_date.replace(year=trip.start_date.year + 1)
        except ValueError:  # 29 February
            later = None
        if later and today <= later <= today + timedelta(days=60):
            if trip.end_date:
                trip.end_date = later + (trip.end_date - trip.start_date)
            trip.start_date = later
    if trip.start_date and trip.start_date < today:
        trip.start_date = trip.end_date = None
    if days and 1 <= days <= 60:
        # What the user typed beats the model's arithmetic.
        trip.duration_days = days
        trip.end_date = trip.start_date + timedelta(days=days - 1) if trip.start_date else None
    if trip.start_date and trip.end_date:
        days = (trip.end_date - trip.start_date).days + 1
        if 1 <= days <= 60:
            trip.duration_days = days
        else:
            trip.end_date = None
    return trip


def missing_fields(trip: TripDetails) -> list[str]:
    required = {
        "source": trip.source,
        "destination": trip.destination,
        "dates": trip.start_date or trip.duration_days,
        "budget": trip.budget_inr,
        "members": trip.members,
    }
    return [name for name, value in required.items() if not value]
