"""Time both NVIDIA models on sample trip requests: uv run python scripts/time_models.py"""

import time

import httpx

from server.ai.extractor import extract_trip, missing_fields, today_in_india
from server.ai.llm_service import LLMError, LLMService
from server.config import get_settings

PROMPTS = [
    "4-day family trip from Chennai to Tiruvannamalai for 4 members under 20000, comfortable stay",
    "me and my wife want a honeymoon in Munnar from Bangalore, budget 45k, 5 days",
    "solo trip to Hampi this weekend, cheapest possible",
    "6 friends Coimbatore to Goa next month by train, 8000 per person, 4 days, veg food",
    "plan something in Ooty",
]

settings = get_settings()
# NVIDIA only, so a slow or failing model is not hidden by the fallback.
empty = type(settings.gemini_api_key)("")
base = settings.model_copy(update={"gemini_api_key": empty, "groq_api_key": empty})

with httpx.Client(timeout=90) as http:
    for name in (base.nvidia_model_fast, base.nvidia_model_main):
        llm = LLMService(base.model_copy(update={"nvidia_model_fast": name}), http)
        print(f"\n{name}")
        for prompt in PROMPTS:
            start = time.perf_counter()
            try:
                trip, _ = extract_trip(llm, prompt, today_in_india())
                result = trip.model_dump(exclude_none=True, mode="json")
                result["missing"] = missing_fields(trip)
            except LLMError as error:
                result = str(error)
            print(f"  {time.perf_counter() - start:5.1f}s  {result}")
