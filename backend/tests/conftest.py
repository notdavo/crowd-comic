import asyncio
import os
import sys
from collections.abc import AsyncIterator, Iterator, Sequence
from decimal import Decimal
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from crowdcomic.api.deps import get_budget_ledger, get_settings_reader
from crowdcomic.budget.ledger import BudgetRefused, BudgetState, RefusalCode, Settlement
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


class FakeLedger:
    """In-memory BudgetLedger: records calls, refuses on demand."""

    def __init__(self) -> None:
        self.refuse: RefusalCode | None = None
        self.error: Exception | None = None
        self.reserved: list[dict[str, Any]] = []
        self.settled: dict[int, Settlement] = {}
        self.released: dict[int, str | None] = {}
        self.fail_settle = False
        self.state_value = BudgetState(
            ai_enabled=True,
            daily_limit=Decimal("1"),
            daily_used=Decimal("0"),
            comic_id=None,
            comic_limit=None,
            comic_used=Decimal("0"),
        )

    async def reserve(self, **kwargs: Any) -> int:
        if self.refuse:
            raise BudgetRefused(self.refuse)
        self.reserved.append(kwargs)
        return len(self.reserved)

    async def settle(self, usage_id: int, s: Settlement) -> bool:
        if self.fail_settle:
            raise RuntimeError("db down")
        self.settled[usage_id] = s
        return True

    async def release(self, usage_id: int, error: str | None = None) -> bool:
        self.released[usage_id] = error
        return True

    async def state(self) -> BudgetState:
        if self.error:
            raise self.error
        return self.state_value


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
def fake_ledger(app: FastAPI) -> FakeLedger:
    ledger = FakeLedger()
    app.dependency_overrides[get_budget_ledger] = lambda: ledger
    return ledger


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
