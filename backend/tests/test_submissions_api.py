"""POST /api/rounds/{id}/submissions and GET .../submissions/me with a fake repo and a fixed
signed-in user (V5, #73). Token checks themselves are covered in test_auth.py."""

import uuid
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from crowdcomic.api.deps import current_user, get_submission_repo, get_user_repo
from crowdcomic.api.routes import ip_hash
from crowdcomic.db.submissions import SubmissionRecord, SubmitError
from crowdcomic.db.users import UserRecord
from crowdcomic.ideas import CleanIdea
from tests.conftest import FakeSettingsReader, make_settings

ROUND = uuid.UUID("aaaaaaaa-0000-4000-8000-000000000001")
USER = UserRecord(
    id=uuid.UUID("11111111-2222-3333-4444-555555555555"),
    email="ana@example.test",
    display_name="Ana",
    role="user",
    is_banned=False,
    confirmed=True,
    created_at=datetime(2026, 12, 16, tzinfo=UTC),
)


class FakeSubmissions:
    def __init__(self) -> None:
        self.rows: dict[tuple[uuid.UUID, uuid.UUID], SubmissionRecord] = {}
        self.calls: list[tuple[uuid.UUID, uuid.UUID, CleanIdea, str | None]] = []
        self.error: Exception | None = None

    async def create(
        self, round_id: uuid.UUID, user_id: uuid.UUID, idea: CleanIdea, ip_hash: str | None
    ) -> SubmissionRecord:
        self.calls.append((round_id, user_id, idea, ip_hash))
        if self.error:
            raise self.error
        if (round_id, user_id) in self.rows:
            raise SubmitError("already_submitted")
        rec = SubmissionRecord(uuid.uuid4(), round_id, idea.body, "accepted", datetime.now(UTC))
        self.rows[(round_id, user_id)] = rec
        return rec

    async def get_mine(self, round_id: uuid.UUID, user_id: uuid.UUID) -> SubmissionRecord | None:
        if self.error:
            raise self.error
        return self.rows.get((round_id, user_id))


@pytest.fixture
def repo(app: FastAPI, fake_reader: FakeSettingsReader) -> FakeSubmissions:
    fake = FakeSubmissions()
    app.dependency_overrides[get_submission_repo] = lambda: fake
    app.dependency_overrides[current_user] = lambda: USER
    return fake


URL = f"/api/rounds/{ROUND}/submissions"


async def test_submit_then_read_back(client: AsyncClient, repo: FakeSubmissions) -> None:
    res = await client.post(URL, json={"body": "  Mia opens   the hatch  "})
    assert res.status_code == 201
    body = res.json()
    assert body["body"] == "Mia opens the hatch"
    assert body["status"] == "accepted"
    assert res.headers["cache-control"] == "private, no-store"
    _, user_id, idea, _ = repo.calls[0]
    assert user_id == USER.id and idea.body_norm == "mia opens the hatch"

    mine = await client.get(f"{URL}/me")
    assert mine.status_code == 200
    assert mine.json()["id"] == body["id"]


async def test_no_idea_yet_is_null(client: AsyncClient, repo: FakeSubmissions) -> None:
    res = await client.get(f"{URL}/me")
    assert res.status_code == 200
    assert res.json() is None


async def test_second_idea_is_409(client: AsyncClient, repo: FakeSubmissions) -> None:
    assert (await client.post(URL, json={"body": "Mia opens the hatch"})).status_code == 201
    res = await client.post(URL, json={"body": "Bolt closes the hatch"})
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "already_submitted"


@pytest.mark.parametrize(
    ("code", "http"),
    [("round_not_found", 404), ("round_closed", 409), ("duplicate", 409)],
)
async def test_repo_refusals(
    client: AsyncClient, repo: FakeSubmissions, code: Any, http: int
) -> None:
    repo.error = SubmitError(code)
    res = await client.post(URL, json={"body": "Mia opens the hatch"})
    assert res.status_code == http
    assert res.json()["detail"]["code"] == code
    assert res.json()["detail"]["message"]


async def test_rule_violation_is_422_and_never_reaches_db(
    client: AsyncClient, repo: FakeSubmissions
) -> None:
    res = await client.post(URL, json={"body": "read http://spam.example"})
    assert res.status_code == 422
    assert res.json()["detail"] == {
        "code": "has_url",
        "message": "Links aren't allowed. Describe the idea in words.",
    }
    assert repo.calls == []


async def test_length_limit_comes_from_settings(
    client: AsyncClient, repo: FakeSubmissions, fake_reader: FakeSettingsReader
) -> None:
    fake_reader.values = {"max_idea_chars": 20}
    res = await client.post(URL, json={"body": "Mia opens the big round hatch"})
    assert res.status_code == 422
    assert res.json()["detail"]["code"] == "too_long"


async def test_oversized_payload_rejected(client: AsyncClient, repo: FakeSubmissions) -> None:
    res = await client.post(URL, json={"body": "a" * 2001})
    assert res.status_code == 422
    assert repo.calls == []


async def test_db_down_is_503(client: AsyncClient, repo: FakeSubmissions) -> None:
    repo.error = psycopg.OperationalError("down")
    assert (await client.post(URL, json={"body": "Mia opens the hatch"})).status_code == 503
    assert (await client.get(f"{URL}/me")).status_code == 503


async def test_settings_down_is_503(
    client: AsyncClient, repo: FakeSubmissions, fake_reader: FakeSettingsReader
) -> None:
    fake_reader.error = psycopg.OperationalError("down")
    assert (await client.post(URL, json={"body": "Mia opens the hatch"})).status_code == 503


async def test_requires_sign_in() -> None:
    from httpx import ASGITransport

    from crowdcomic.main import create_app

    app = create_app(make_settings(supabase_url="https://proj.supabase.test"))
    app.dependency_overrides[get_submission_repo] = FakeSubmissions
    app.dependency_overrides[get_user_repo] = lambda: None  # never reached without a token
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        res = await c.post(URL, json={"body": "Mia opens the hatch"})
        assert res.status_code == 401
        assert (await c.get(f"{URL}/me")).status_code == 401


async def test_bad_round_id_is_422(client: AsyncClient, repo: FakeSubmissions) -> None:
    res = await client.post("/api/rounds/not-a-uuid/submissions", json={"body": "Mia waves"})
    assert res.status_code == 422


class _Req:
    def __init__(self, host: str | None, salt: str | None) -> None:
        self.client = type("C", (), {"host": host})() if host else None
        settings = make_settings(ip_hash_salt=salt)
        self.app = type("A", (), {"state": type("S", (), {"settings": settings})()})()


def test_ip_hash_is_keyed_and_never_raw() -> None:
    h = ip_hash(_Req("203.0.113.7", "pepper"))  # type: ignore[arg-type]
    assert h and "203.0.113.7" not in h and len(h) == 64
    assert h == ip_hash(_Req("203.0.113.7", "pepper"))  # type: ignore[arg-type]
    assert h != ip_hash(_Req("203.0.113.7", "other"))  # type: ignore[arg-type]
    assert ip_hash(_Req("203.0.113.7", None)) is None  # type: ignore[arg-type]
    assert ip_hash(_Req(None, "pepper")) is None  # type: ignore[arg-type]
