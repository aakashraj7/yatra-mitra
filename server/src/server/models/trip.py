from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

Category = Literal[
    "family", "honeymoon", "friends", "solo", "business", "educational", "adventure"
]


class TripDetails(BaseModel):
    """What we know about a trip so far. Anything unknown stays None."""

    source: str | None = None
    destination: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    duration_days: int | None = Field(None, ge=1, le=60)
    members: int | None = Field(None, ge=1, le=100)
    budget_inr: int | None = Field(None, ge=1)
    category: Category | None = None
    travel_mode: Literal["flight", "train", "bus", "any"] | None = None
    stay_tier: Literal["budget", "comfort", "luxury"] | None = None
    priority: Literal["budget", "comfort", "balanced"] | None = None
    food: str | None = None
    special_requirements: str | None = None


class ExtractedTrip(TripDetails):
    outside_india: bool = False


class ChatRequest(BaseModel):
    message: str = Field(min_length=2, max_length=500)


class ParsePromptRequest(BaseModel):
    prompt: str = Field(min_length=3, max_length=1000)
    # Details from an earlier reply, so the user only has to type what was missing.
    known: TripDetails | None = None


class ParsePromptResponse(BaseModel):
    trip: TripDetails
    missing_fields: list[str]
    model_used: str
