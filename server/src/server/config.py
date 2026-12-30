from functools import lru_cache
from pathlib import Path

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

ENV_FILE = Path(__file__).resolve().parents[2] / ".env"


class Settings(BaseSettings):
    """Values come from environment variables first, then server/.env."""

    model_config = SettingsConfigDict(env_file=ENV_FILE, extra="ignore")

    app_env: str = "development"
    frontend_url: str = "http://localhost:5173"

    mongodb_uri: str = "mongodb://localhost:27017/ai_trip_planner"

    # No default: the app must not start with a guessable signing key.
    jwt_secret_key: SecretStr = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    # LLM providers. A provider with an empty key is skipped.
    nvidia_api_key: SecretStr = SecretStr("")
    gemini_api_key: SecretStr = SecretStr("")
    groq_api_key: SecretStr = SecretStr("")
    nvidia_model_fast: str = "nvidia/nemotron-3.5-lightning-30b-a3b"
    nvidia_model_main: str = "nvidia/nemotron-3-ultra-550b-a55b"
    gemini_model: str = "gemini-3.1-flash-lite"
    groq_model: str = "openai/gpt-oss-20b"
    # Travel services. An empty key switches that service off or to its fallback.
    geoapify_api_key: SecretStr = SecretStr("")
    tomtom_api_key: SecretStr = SecretStr("")
    travelpayouts_api_token: SecretStr = SecretStr("")
    serpapi_api_key: SecretStr = SecretStr("")
    tavily_api_key: SecretStr = SecretStr("")
    exa_api_key: SecretStr = SecretStr("")
    nominatim_user_agent: str = "yatra-mitra/0.1"

    llm_timeout_seconds: float = 45


@lru_cache
def get_settings() -> Settings:
    return Settings()
