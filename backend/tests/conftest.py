import asyncio
import os
import sys
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from crowdcomic.api.deps import get_settings_reader
from crowdcomic.main import create_app
from crowdcomic.settings import Settings

if sys.platform == "win32":  # psycopg's async driver needs a selector loop on Windows
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())  # type: ignore[attr-defined,unused-ignore]


class FakeSettingsReader:
    def __init__(self, values: dict[str, Any] | None = None, error: Exception | None = None):
        self.values = values if values is not None else {"max_idea_chars": 280}
        self.error = error

    async def get_many(self, keys: Sequence[str]) -> dict[str, Any]:
        if self.error:
            raise self.error
        return {k: v for k, v in self.values.items() if k in keys}


def make_settings(**overrides: Any) -> Settings:
    base: dict[str, Any] = {"env": "test", "database_url": None, "_env_file": None}
    return Settings(**(base | overrides))


@pytest.fixture
def app() -> FastAPI:
    return create_app(make_settings(cors_origins="http://localhost:5173,https://example.app"))


@pytest.fixture
def fake_reader(app: FastAPI) -> FakeSettingsReader:
    reader = FakeSettingsReader()
    app.dependency_overrides[get_settings_reader] = lambda: reader
    return reader


@pytest.fixture
async def client(app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


@pytest.fixture(scope="session")
def database_url() -> str:
    secret = Settings().database_url
    url = os.environ.get("DATABASE_URL") or (secret.get_secret_value() if secret else "")
    if not url or "<DB_PASSWORD>" in url:
        pytest.skip("DATABASE_URL not set (or still the .env.example placeholder)")
    return url


@pytest.fixture
def conn(database_url: str) -> Iterator[psycopg.Connection]:
    """A connection whose whole test runs in a transaction that is rolled back."""
    with psycopg.connect(database_url) as c, c.transaction(force_rollback=True):
        yield c
