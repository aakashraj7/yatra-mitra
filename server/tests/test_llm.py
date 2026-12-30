import json
from datetime import date

import httpx
import pytest

from server.ai.extractor import merge, missing_fields, redact, typed_days
from server.ai.llm_service import LLMError, LLMService
from server.config import Settings
from server.models.trip import ExtractedTrip, TripDetails

TODAY = date(2026, 1, 10)


def service(handler, nvidia="n-key", gemini="g-key", groq="q-key"):
    settings = Settings(
        _env_file=None,
        jwt_secret_key="x" * 32,
        nvidia_api_key=nvidia,
        gemini_api_key=gemini,
        groq_api_key=groq,
    )
    return LLMService(settings, httpx.Client(transport=httpx.MockTransport(handler)))


def nvidia_reply(text):
    return httpx.Response(200, json={"choices": [{"message": {"content": text}}]})


def gemini_reply(text):
    parts = [{"text": "thinking {", "thought": True}, {"text": text}]
    return httpx.Response(200, json={"candidates": [{"content": {"parts": parts}}]})


def ask(llm):
    return llm.generate_json("system", "user", ExtractedTrip)


def test_nvidia_answers_with_fenced_json():
    trip, model = ask(service(lambda r: nvidia_reply('```json\n{"members": 4}\n```')))
    assert trip.members == 4 and model.startswith("nvidia/")


def test_falls_back_to_gemini_on_rate_limit():
    def handler(request):
        if "nvidia" in request.url.host:
            return httpx.Response(429)
        return gemini_reply(json.dumps({"destination": "Ooty"}))

    trip, model = ask(service(handler))
    assert trip.destination == "Ooty" and model.startswith("gemini")


def test_falls_back_to_groq_last():
    def handler(request):
        if "groq" in request.url.host:
            return nvidia_reply('{"members": 3}')
        return httpx.Response(503)

    trip, model = ask(service(handler))
    assert trip.members == 3 and model.startswith("openai/")


def test_invalid_reply_is_retried_once():
    replies = iter(["not json", '{"members": 2}'])
    trip, _ = ask(service(lambda r: nvidia_reply(next(replies))))
    assert trip.members == 2


def test_error_when_everything_fails():
    calls = []

    def handler(request):
        calls.append(request.url.host)
        raise httpx.ConnectTimeout("slow")

    with pytest.raises(LLMError):
        ask(service(handler))
    assert len(calls) == 3


def test_provider_without_key_is_skipped():
    with pytest.raises(LLMError):
        ask(service(lambda r: pytest.fail("must not be called"), nvidia="", gemini="", groq=""))


def test_redact():
    assert redact("call 98765 43210 or a.b@mail.com, budget 200000") == (
        "call [phone] or [email], budget 200000"
    )


def test_merge_and_missing_fields():
    known = TripDetails(source="Chennai", destination="Madurai", members=2)
    new = ExtractedTrip(start_date=date(2026, 2, 1), end_date=date(2026, 2, 4), budget_inr=9000)
    trip = merge(known, new, TODAY)
    assert trip.duration_days == 4 and missing_fields(trip) == []
    past = merge(None, ExtractedTrip(start_date=date(2025, 1, 1)), TODAY)
    assert past.start_date is None
    assert missing_fields(past) == ["source", "destination", "dates", "budget", "members"]


def test_a_wrong_year_near_new_year_is_corrected():
    today = date(2026, 12, 30)
    new = TripDetails(start_date=date(2026, 1, 2), end_date=date(2026, 1, 4))
    trip = merge(None, new, today)
    assert (trip.start_date, trip.end_date) == (date(2027, 1, 2), date(2027, 1, 4))
    assert merge(None, TripDetails(start_date=date(2026, 6, 1)), today).start_date is None


def test_a_typed_trip_length_beats_the_model():
    assert typed_days("2 days in Madurai") == typed_days("a two-day trip") == 2
    assert typed_days("leaving in 5 days") is None
    assert typed_days("2 days in Ooty and 3 days in Mysuru") is None
    wrong = TripDetails(start_date=date(2027, 1, 8), end_date=date(2027, 1, 10))
    trip = merge(None, wrong, date(2027, 1, 1), 2)
    assert (trip.end_date, trip.duration_days) == (date(2027, 1, 9), 2)
