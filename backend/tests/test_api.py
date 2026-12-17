import dataclasses
import json
import logging
from decimal import Decimal

import psycopg
import pytest
from httpx import AsyncClient

from crowdcomic.logging_setup import JsonFormatter, request_id_var
from crowdcomic.settings import Settings
from tests.conftest import FakeLedger, FakeSettingsReader, make_settings


async def test_health_without_db(client: AsyncClient) -> None:
    res = await client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["db"] == "not_configured"
    assert body["ai_mode"] == "fake"


async def test_config_returns_public_settings(
    client: AsyncClient, fake_reader: FakeSettingsReader, fake_ledger: FakeLedger
) -> None:
    fake_reader.values = {"max_idea_chars": 200, "daily_budget_usd": 1.0}
    res = await client.get("/api/config")
    assert res.status_code == 200
    # nothing beyond the public allow-list: no limits, no spend figures
    assert res.json() == {"max_idea_chars": 200, "ai_status": "ok"}


@pytest.mark.parametrize(
    ("enabled", "used", "status"),
    [(False, "0", "paused"), (True, "0.9", "budget_exhausted"), (True, "0.5", "ok")],
)
async def test_config_ai_status(
    client: AsyncClient,
    fake_reader: FakeSettingsReader,
    fake_ledger: FakeLedger,
    enabled: bool,
    used: str,
    status: str,
) -> None:
    fake_ledger.state_value = dataclasses.replace(
        fake_ledger.state_value, ai_enabled=enabled, daily_used=Decimal(used)
    )
    res = await client.get("/api/config")
    assert res.json()["ai_status"] == status


async def test_config_budget_read_error_is_503(
    client: AsyncClient, fake_reader: FakeSettingsReader, fake_ledger: FakeLedger
) -> None:
    fake_ledger.error = psycopg.OperationalError("down")
    res = await client.get("/api/config")
    assert res.status_code == 503


async def test_config_db_error_is_503(
    client: AsyncClient, fake_reader: FakeSettingsReader, fake_ledger: FakeLedger
) -> None:
    fake_reader.error = psycopg.OperationalError("down")
    res = await client.get("/api/config")
    assert res.status_code == 503


async def test_config_missing_key_is_500(
    client: AsyncClient, fake_reader: FakeSettingsReader, fake_ledger: FakeLedger
) -> None:
    fake_reader.values = {}
    res = await client.get("/api/config")
    assert res.status_code == 500


async def test_config_without_database_is_503(client: AsyncClient) -> None:
    res = await client.get("/api/config")
    assert res.status_code == 503


async def test_request_id_is_echoed_or_generated(client: AsyncClient) -> None:
    res = await client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert res.headers["x-request-id"] == "abc-123"
    res = await client.get("/health")
    assert len(res.headers["x-request-id"]) == 32


async def test_cors_allow_list(client: AsyncClient) -> None:
    allowed = await client.get("/health", headers={"Origin": "https://example.app"})
    assert allowed.headers["access-control-allow-origin"] == "https://example.app"
    blocked = await client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in blocked.headers


def test_cors_origins_parsing() -> None:
    s = make_settings(cors_origins=" https://a.app/ , http://localhost:5173 ,")
    assert s.cors_origins == ["https://a.app", "http://localhost:5173"]


def test_secrets_are_not_printed() -> None:
    s = Settings(_env_file=None, openai_api_key="sk-secret", database_url="postgresql://x:pw@h/db")  # type: ignore[call-arg]
    assert "sk-secret" not in repr(s)
    assert "pw@" not in repr(s)


def test_json_log_line_has_request_id() -> None:
    token = request_id_var.set("rid-1")
    try:
        record = logging.makeLogRecord({"msg": "hello %s", "args": ("x",), "levelname": "INFO"})
        record.status = 200
        line = json.loads(JsonFormatter().format(record))
    finally:
        request_id_var.reset(token)
    assert line["msg"] == "hello x"
    assert line["request_id"] == "rid-1"
    assert line["status"] == 200


@pytest.mark.parametrize("bad", ["", "x" * 65, "a\nb"])
async def test_bad_request_id_is_replaced(client: AsyncClient, bad: str) -> None:
    res = await client.get("/health", headers={"X-Request-ID": bad})
    assert res.headers["x-request-id"] != bad
