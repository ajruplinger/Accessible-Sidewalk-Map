"""Application settings loaded from environment variables and an optional local .env file."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration shared by the API and database pool."""

    database_url: str = "postgresql://sidewalks:sidewalks@localhost:5432/sidewalks"
    llm_api_key: str | None = None
    trust_proxy_headers: bool = False
    max_snap_m: float = 500.0

    model_config = SettingsConfigDict(
        env_file=Path(__file__).resolve().parents[2] / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )


settings = Settings()
