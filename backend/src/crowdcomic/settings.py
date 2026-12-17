"""Typed configuration from environment variables (and backend/.env locally)."""

from functools import lru_cache
from typing import Annotated, Literal

from pydantic import SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    env: Literal["dev", "test", "prod"] = "dev"
    log_level: str = "INFO"

    # Session-pooler connection string. Optional so the app (and /health) still starts without it.
    database_url: SecretStr | None = None

    # Supabase project URL + secret (service-role) key: Storage uploads (seed, publishing).
    supabase_url: str | None = None
    supabase_secret_key: SecretStr | None = None

    # Key for hashing client IPs (HMAC-SHA256) before they are stored. Unset: no IP hash is kept.
    ip_hash_salt: SecretStr | None = None

    # Shared secret pg_cron sends to POST /internal/tick (header X-Tick-Secret). Unset: the
    # endpoint answers 404, so nothing outside the backend can start pipeline work.
    tick_secret: SecretStr | None = None

    # Origins allowed to call the API from a browser. Comma-separated in the environment.
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:5173"]

    # fake: deterministic adapters at $0 (tests, dev). real: paid provider calls.
    ai_mode: Literal["fake", "real"] = "fake"
    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, value: object) -> object:
        if isinstance(value, str):
            return [o.strip().rstrip("/") for o in value.split(",") if o.strip()]
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
