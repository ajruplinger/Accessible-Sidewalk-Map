"""Application settings loaded from environment variables and an optional local .env file."""

from pathlib import Path

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration shared by the API and database pool."""

    database_url: str = "postgresql://sidewalks:sidewalks@localhost:5432/sidewalks"
    llm_api_key: str | None = None
    llm_model: str = "claude-haiku-5-5"
    trust_proxy_headers: bool = False
    max_snap_m: float = 500.0

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @field_validator("llm_api_key")
    @classmethod
    def _blank_key_means_missing(cls, value: str | None) -> str | None:
        """Treat a blank key as no key. Production passes "" when LLM_API_KEY isn't set."""
        return (value or "").strip() or None


settings = Settings()
