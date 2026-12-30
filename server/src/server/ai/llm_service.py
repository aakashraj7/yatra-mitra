"""Ask an LLM for JSON: NVIDIA first, then Gemini Flash-Lite, then Groq."""

import json
import logging
from typing import Literal, TypeVar

import httpx
from pydantic import BaseModel, ValidationError

from server.config import Settings

NVIDIA_URL = "https://integrate.api.nvidia.com/v1/chat/completions"
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"

Tier = Literal["fast", "main"]
log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    """No provider returned a usable answer."""


def parse_json(text: str, schema: type[T]) -> T:
    # Models sometimes wrap JSON in code fences or add a sentence around it.
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("No JSON object in the reply")
    return schema.model_validate(json.loads(text[start : end + 1]))


class LLMService:
    def __init__(self, settings: Settings, http: httpx.Client) -> None:
        self.settings = settings
        self.http = http

    def generate_json(
        self, system: str, user: str, schema: type[T], tier: Tier = "fast"
    ) -> tuple[T, str]:
        """Return the validated reply and the name of the model that wrote it."""
        s = self.settings
        providers = [
            (s.nvidia_api_key, getattr(s, f"nvidia_model_{tier}"), self._nvidia),
            (s.gemini_api_key, s.gemini_model, self._gemini),
            (s.groq_api_key, s.groq_model, self._groq),
        ]
        for key, model, call in providers:
            if not key.get_secret_value():
                continue
            # One retry, only when the reply arrived but was not valid.
            for _ in range(2):
                try:
                    return parse_json(call(key.get_secret_value(), model, system, user), schema), model
                except (ValueError, ValidationError, KeyError, IndexError, TypeError) as error:
                    log.warning("%s gave an invalid reply: %s", model, type(error).__name__)
                except httpx.HTTPError as error:
                    log.warning("%s failed: %s", model, type(error).__name__)
                    break
        raise LLMError("No LLM provider could answer")

    def _nvidia(self, key: str, model: str, system: str, user: str) -> str:
        return self._chat(
            NVIDIA_URL, key, model, system, user,
            max_tokens=4096, chat_template_kwargs={"enable_thinking": False},
        )

    def _groq(self, key: str, model: str, system: str, user: str) -> str:
        return self._chat(GROQ_URL, key, model, system, user)

    def _chat(self, url: str, key: str, model: str, system: str, user: str, **extra) -> str:
        """OpenAI-style chat call, used by both NVIDIA and Groq."""
        response = self.http.post(
            url,
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": user},
                ],
                "temperature": 0.1,
                **extra,
            },
        )
        response.raise_for_status()
        return response.json()["choices"][0]["message"]["content"] or ""

    def _gemini(self, key: str, model: str, system: str, user: str) -> str:
        response = self.http.post(
            GEMINI_URL.format(model=model),
            headers={"x-goog-api-key": key},
            json={
                "systemInstruction": {"parts": [{"text": system}]},
                "contents": [{"role": "user", "parts": [{"text": user}]}],
                "generationConfig": {"temperature": 0.1, "responseMimeType": "application/json"},
            },
        )
        response.raise_for_status()
        parts = response.json()["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts if not p.get("thought"))
