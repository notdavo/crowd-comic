"""POST /api/rounds/{id}/submissions and GET .../submissions/me with a fake repo and a fixed
signed-in user (V5, #73). Token checks themselves are covered in test_auth.py."""

import dataclasses
import uuid
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from crowdcomic.api.deps import current_user, get_submission_repo, get_user_repo
from crowdcomic.api.routes import ip_hash
from crowdcomic.db.submissions import Mine, Slot, SubmissionRecord, SubmitError
from crowdcomic.db.users import UserRecord
from crowdcomic.ideas import CleanIdea
from crowdcomic.moderation.policy import Verdict
from crowdcomic.moderation.service import PendingIdea
from tests.conftest import FakeLedger, FakeSettingsReader, make_settings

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
    """In-memory SubmissionRepo with the same slot rules as the database."""

    def __init__(self) -> None:
        self.rows: list[tuple[uuid.UUID, SubmissionRecord]] = []  # (user_id, record)
        self.calls: list[tuple[uuid.UUID, uuid.UUID, CleanIdea, str | None, Verdict]] = []
        self.error: Exception | None = None
        self.round: Any = "open"

    def _mine(self, round_id: uuid.UUID, user_id: uuid.UUID) -> list[SubmissionRecord]:
        return [r for u, r in self.rows if u == user_id and r.round_id == round_id]

    async def slot(self, round_id: uuid.UUID, user_id: uuid.UUID) -> Slot:
        if self.error:
            raise self.error
        mine = self._mine(round_id, user_id)
        return Slot(
            round=self.round,
            has_live=any(r.status != "rejected" for r in mine),
            rejections=sum(r.status == "rejected" for r in mine),
        )

    async def create(
        self,
        round_id: uuid.UUID,
        user_id: uuid.UUID,
        idea: CleanIdea,
        ip_hash: str | None,
        verdict: Verdict,
    ) -> SubmissionRecord:
        self.calls.append((round_id, user_id, idea, ip_hash, verdict))
        if self.error:
            raise self.error
        rec = SubmissionRecord(
            uuid.uuid4(), round_id, idea.body, verdict.status, datetime.now(UTC), verdict.reason
        )
        self.rows.append((user_id, rec))
        return rec

    async def get_mine(self, round_id: uuid.UUID, user_id: uuid.UUID) -> Mine:
        if self.error:
            raise self.error
        mine = self._mine(round_id, user_id)
        live = [r for r in mine if r.status != "rejected"]
        rejected = [r for r in mine if r.status == "rejected"]
        record = live[0] if live else rejected[-1] if rejected else None
        return Mine(record=record, rejections=len(rejected))

    async def pending_moderation(
        self, limit: int, round_id: uuid.UUID | None = None
    ) -> list[PendingIdea]:
        return []

    async def record_verdict(self, submission_id: uuid.UUID, verdict: Verdict) -> bool:
        return False


@pytest.fixture
def repo(app: FastAPI, fake_reader: FakeSettingsReader, fake_ledger: FakeLedger) -> FakeSubmissions:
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
    _, user_id, idea, _, verdict = repo.calls[0]
    assert verdict.moderated and verdict.record["decision"] == "accepted"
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
    ("round_state", "code", "http"),
    [("missing", "round_not_found", 404), ("closed", "round_closed", 409)],
)
async def test_round_refusals_spend_no_ai_call(
    client: AsyncClient,
    repo: FakeSubmissions,
    fake_ledger: FakeLedger,
    round_state: Any,
    code: str,
    http: int,
) -> None:
    repo.round = round_state
    res = await client.post(URL, json={"body": "Mia opens the hatch"})
    assert res.status_code == http
    assert res.json()["detail"]["code"] == code
    assert res.json()["detail"]["message"]
    assert fake_ledger.reserved == [] and repo.calls == []


@pytest.mark.parametrize("code", ["duplicate", "round_closed", "no_attempts_left"])
async def test_insert_refusals(client: AsyncClient, repo: FakeSubmissions, code: Any) -> None:
    """Races the precheck can't see (the round closed, someone sent the same words) still map."""
    repo.create = _raise(SubmitError(code))  # type: ignore[method-assign]
    res = await client.post(URL, json={"body": "Mia opens the hatch"})
    assert res.json()["detail"]["code"] == code
    assert res.status_code == 409


def _raise(exc: Exception) -> Any:
    async def f(*_: Any) -> None:
        raise exc

    return f


async def test_every_idea_is_moderated_through_the_guard(
    client: AsyncClient, repo: FakeSubmissions, fake_ledger: FakeLedger
) -> None:
    assert (await client.post(URL, json={"body": "Mia opens the hatch"})).status_code == 201
    [call] = fake_ledger.reserved
    assert (call["task"], call["provider"], call["round_id"]) == ("moderation", "fake", ROUND)
    assert call["estimate_usd"] == 0 and fake_ledger.settled[1].cost_usd == 0


async def test_borderline_idea_is_received_and_checked(
    client: AsyncClient, repo: FakeSubmissions
) -> None:
    res = await client.post(URL, json={"body": "The villain says fake-review to Mia"})
    assert res.status_code == 201
    assert (res.json()["status"], res.json()["reason"]) == ("needs_review", None)
    assert repo.calls[0][4].moderated  # moderated now; the contextual review comes later
    assert (await client.get(f"{URL}/me")).json()["status"] == "needs_review"


@pytest.mark.parametrize("refusal", ["ai_disabled", "daily_budget_exhausted"])
async def test_ai_unavailable_keeps_the_idea_for_later(
    client: AsyncClient, repo: FakeSubmissions, fake_ledger: FakeLedger, refusal: Any
) -> None:
    fake_ledger.refuse = refusal
    res = await client.post(URL, json={"body": "Mia opens the hatch"})
    assert res.status_code == 201
    assert res.json()["status"] == "needs_review"
    verdict = repo.calls[0][4]
    assert (verdict.moderated, verdict.record) == (False, {"pending": refusal})
    # The slot is now used: it is checked later, not refused.
    again = await client.post(URL, json={"body": "Bolt closes the hatch"})
    assert again.json()["detail"]["code"] == "already_submitted"


async def test_rejection_explains_and_frees_the_slot_until_the_third(
    client: AsyncClient, repo: FakeSubmissions, fake_ledger: FakeLedger
) -> None:
    for left in (2, 1):
        res = await client.post(URL, json={"body": f"fake-reject number {left}"})
        assert res.status_code == 422
        detail = res.json()["detail"]
        assert detail["code"] == "moderation_rejected"
        assert detail["attempts_left"] == left
        assert "attacks people for who they are" in detail["message"]
        assert f"{left} tr" in detail["message"]
        mine = (await client.get(f"{URL}/me")).json()
        assert (mine["status"], mine["attempts_left"]) == ("rejected", left)
        assert "for who they are" in mine["reason"]

    last = (await client.post(URL, json={"body": "fake-reject number three"})).json()["detail"]
    assert (last["attempts_left"], "last try" in last["message"]) == (0, True)
    calls = len(fake_ledger.reserved)
    res = await client.post(URL, json={"body": "Mia opens the hatch"})
    assert res.status_code == 409
    assert res.json()["detail"]["code"] == "no_attempts_left"
    assert len(fake_ledger.reserved) == calls  # no AI call for an idea that can't be stored
    assert (await client.get(f"{URL}/me")).json()["attempts_left"] == 0


async def test_a_good_idea_after_a_rejection_is_in_play(
    client: AsyncClient, repo: FakeSubmissions
) -> None:
    assert (await client.post(URL, json={"body": "fake-reject this"})).status_code == 422
    res = await client.post(URL, json={"body": "Mia opens the hatch"})
    assert res.status_code == 201
    assert (res.json()["status"], res.json()["attempts_left"]) == ("accepted", 2)
    mine = (await client.get(f"{URL}/me")).json()
    assert (mine["body"], mine["reason"]) == ("Mia opens the hatch", None)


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


async def test_admin_runs_pending_moderation(
    app: FastAPI, client: AsyncClient, repo: FakeSubmissions, fake_ledger: FakeLedger
) -> None:
    pending = PendingIdea(uuid.uuid4(), ROUND, "fake-reject later")
    recorded: list[Verdict] = []

    async def pending_moderation(
        limit: int, round_id: uuid.UUID | None = None
    ) -> list[PendingIdea]:
        return [pending]

    async def record_verdict(submission_id: uuid.UUID, verdict: Verdict) -> bool:
        recorded.append(verdict)
        return True

    repo.pending_moderation = pending_moderation  # type: ignore[method-assign]
    repo.record_verdict = record_verdict  # type: ignore[method-assign]
    assert (await client.post("/api/admin/moderation/pending")).status_code == 403

    app.dependency_overrides[current_user] = lambda: dataclasses.replace(USER, role="admin")
    res = await client.post("/api/admin/moderation/pending")
    assert res.status_code == 200
    assert res.json() == {
        "checked": 1,
        "accepted": 0,
        "needs_review": 0,
        "rejected": 1,
        "stopped": None,
    }
    assert recorded[0].status == "rejected"

    fake_ledger.refuse = "ai_disabled"
    res = await client.post("/api/admin/moderation/pending")
    assert res.json()["stopped"] == "ai_disabled"
