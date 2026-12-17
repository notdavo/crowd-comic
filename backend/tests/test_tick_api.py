"""POST /internal/tick (shared secret, runs after the response) and POST /api/admin/tick
(admin run-now) with a fake pipeline (V9, #77)."""

import dataclasses
import uuid
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from crowdcomic.api.deps import current_user, get_pipeline
from crowdcomic.main import create_app
from crowdcomic.pipeline.tick import TickReport
from tests.conftest import make_settings
from tests.test_submissions_api import USER

SECRET = "tick-secret-for-tests"  # noqa: S105  (test value)


class FakePipeline:
    def __init__(self) -> None:
        self.calls: list[uuid.UUID | None] = []

    async def tick(self, *, only_round: uuid.UUID | None = None) -> TickReport:
        self.calls.append(only_round)
        return TickReport(
            round_id=str(only_round) if only_round else None,
            step="closed",
            outcome="advanced",
            status="reviewing",
            detail={"x": 1},
        )


def build(secret: str | None) -> tuple[FastAPI, FakePipeline]:
    app = create_app(make_settings(tick_secret=secret))
    fake = FakePipeline()
    app.dependency_overrides[get_pipeline] = lambda: fake
    return app, fake


@pytest.fixture
async def tick_app() -> AsyncIterator[tuple[AsyncClient, FakePipeline, FastAPI]]:
    app, fake = build(SECRET)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c, fake, app


async def test_tick_needs_the_secret(tick_app: Any) -> None:
    client, fake, _ = tick_app
    assert (await client.post("/internal/tick")).status_code == 401
    wrong = await client.post("/internal/tick", headers={"X-Tick-Secret": "nope"})
    assert wrong.status_code == 401
    assert fake.calls == []


async def test_tick_accepts_then_runs_one_step(tick_app: Any) -> None:
    client, fake, _ = tick_app
    res = await client.post("/internal/tick", headers={"X-Tick-Secret": SECRET})
    assert res.status_code == 202
    assert res.json() == {"accepted": True, "busy": False}
    assert fake.calls == [None]  # the background task ran after the response


async def test_tick_is_off_without_a_configured_secret() -> None:
    app, fake = build(None)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        res = await c.post("/internal/tick", headers={"X-Tick-Secret": "anything"})
    assert res.status_code == 404 and fake.calls == []


async def test_tick_is_not_in_the_public_schema(tick_app: Any) -> None:
    client, _, _ = tick_app
    spec = (await client.get("/openapi.json")).json()
    assert "/internal/tick" not in spec["paths"]


async def test_admin_run_now(tick_app: Any) -> None:
    client, fake, app = tick_app
    app.dependency_overrides[current_user] = lambda: USER
    assert (await client.post("/api/admin/tick")).status_code == 403

    app.dependency_overrides[current_user] = lambda: dataclasses.replace(USER, role="admin")
    rid = uuid.uuid4()
    res = await client.post("/api/admin/tick", params={"round_id": str(rid)})
    assert res.status_code == 200
    assert res.json() == {
        "closed": [],
        "round_id": str(rid),
        "step": "closed",
        "outcome": "advanced",
        "status": "reviewing",
        "detail": {"x": 1},
    }
    assert fake.calls == [rid]


async def test_admin_tick_needs_sign_in(tick_app: Any) -> None:
    client, _, _ = tick_app
    assert (await client.post("/api/admin/tick")).status_code in (401, 503)
