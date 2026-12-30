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


def merge(known: TripDetails | None, new: TripDetails, today: date) -> TripDetails:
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
