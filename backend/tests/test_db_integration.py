"""Runs against a real Postgres with the Supabase migrations applied (dev project or CI's
`supabase db start`). Skipped when DATABASE_URL is not set. Read-only: no rows are changed."""

from collections.abc import AsyncIterator

import psycopg
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from crowdcomic.db.pool import open_pool
from crowdcomic.main import create_app
from tests.conftest import make_settings

pytestmark = pytest.mark.integration


@pytest.fixture
async def db_client(database_url: str) -> AsyncIterator[AsyncClient]:
    app: FastAPI = create_app(make_settings())
    app.state.pool = await open_pool(database_url)
    await app.state.pool.wait(timeout=10)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            yield c
    finally:
        await app.state.pool.close()


async def test_health_reports_db_ok(db_client: AsyncClient) -> None:
    res = await db_client.get("/health")
    assert res.json()["db"] == "ok"


async def test_config_reads_seeded_settings(db_client: AsyncClient) -> None:
    res = await db_client.get("/api/config")
    assert res.status_code == 200
    assert res.json()["max_idea_chars"] == 280


async def test_seeded_defaults(database_url: str) -> None:
    async with await psycopg.AsyncConnection.connect(database_url) as conn:
        cur = await conn.execute("select key, value from public.app_settings")
        rows = dict(await cur.fetchall())
    assert rows["ai_enabled"] is True
    assert rows["daily_budget_usd"] == 1.0
    assert rows["comic_budget_usd"] == 8.0


@pytest.mark.parametrize("role", ["anon", "authenticated"])
async def test_client_roles_cannot_read_app_settings(database_url: str, role: str) -> None:
    async with await psycopg.AsyncConnection.connect(database_url) as conn:
        async with conn.transaction(force_rollback=True):
            await conn.execute(f"set local role {role}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                await conn.execute("select * from public.app_settings")


@pytest.mark.parametrize("role", ["anon", "authenticated"])
async def test_client_roles_cannot_write_app_settings(database_url: str, role: str) -> None:
    async with await psycopg.AsyncConnection.connect(database_url) as conn:
        async with conn.transaction(force_rollback=True):
            await conn.execute(f"set local role {role}")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                await conn.execute(
                    "update public.app_settings set value = 'false' where key = 'ai_enabled'"
                )
