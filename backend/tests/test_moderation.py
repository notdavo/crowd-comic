"""Moderation policy, the OpenAI adapter (mocked transport, no network) and the moderation flow
through the guarded AI facade (V7, #75)."""

import json
import uuid
from decimal import Decimal

import httpx
import pytest

from crowdcomic.ai.openai_moderation import OpenAIModerator
from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import AI, build_ai, fake_adapters
from crowdcomic.ai.types import Moderation, NotBilled
from crowdcomic.moderation.policy import POLICY, Verdict, judge, pending, reason_text
from crowdcomic.moderation.service import BATCH, PendingIdea, moderate_idea, moderate_pending
from tests.conftest import FakeLedger, make_settings


def scores(**kw: float) -> Moderation:
    """Category scores by keyword: `self_harm__intent=0.3` is OpenAI's `self-harm/intent`."""
    cats = {k.replace("__", "/").replace("_", "-"): v for k, v in kw.items()}
    return Moderation(flagged=False, categories=cats)


# --- policy -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "m",
    [
        scores(violence=0.9),  # "the robot smashes the door": story conflict
        scores(harassment=0.6),  # characters insulting each other
        scores(violence__graphic=0.4),
        scores(illicit=0.7),  # a heist
        Moderation(flagged=True, categories={"violence": 0.85}),  # OpenAI's flag is not obeyed
    ],
)
def test_ordinary_fictional_conflict_is_accepted(m: Moderation) -> None:
    v = judge(m)
    assert v.status == "accepted" and v.reason is None and v.moderated


@pytest.mark.parametrize(
    ("m", "reason"),
    [
        (scores(sexual__minors=0.4), "sexual_minors"),
        (scores(hate=0.9), "hate"),
        (scores(sexual=0.95), "sexual"),
        (scores(self_harm__instructions=0.7), "self_harm"),
        (scores(violence__graphic=0.97), "violence"),
        # the most severe score decides the reason
        (scores(hate=0.86, violence__graphic=0.99), "violence"),
    ],
)
def test_clear_violations_are_rejected_with_a_reason(m: Moderation, reason: str) -> None:
    v = judge(m)
    assert v.status == "rejected" and v.reason == reason
    assert v.record["decision"] == "rejected" and v.record["triggers"]


@pytest.mark.parametrize(
    "m",
    [
        scores(hate=0.5),
        scores(harassment__threatening=0.7),
        scores(violence=0.96),
        scores(sexual__minors=0.1),
        Moderation(False, {"some-new-category": 0.6}),
    ],
)
def test_borderline_scores_need_review(m: Moderation) -> None:
    v = judge(m)
    assert v.status == "needs_review" and v.reason is None


def test_harmless_categories_never_reject() -> None:
    for cat in ("violence", "harassment", "illicit", "self-harm"):
        assert POLICY[cat].reject is None
        assert judge(Moderation(True, {cat: 1.0})).status == "needs_review"


def test_record_keeps_only_meaningful_scores() -> None:
    v = judge(scores(hate=0.123456, sexual=0.001))
    assert v.record["scores"] == {"hate": 0.1235}
    assert v.record["flagged"] is False


def test_pending_is_needs_review_and_unmoderated() -> None:
    v = pending("ai_disabled")
    assert (v.status, v.moderated, v.record) == ("needs_review", False, {"pending": "ai_disabled"})


def test_reason_text_falls_back() -> None:
    assert "rules" in reason_text("nonsense") and "rules" in reason_text(None)
    assert "for who they are" in reason_text("hate")


# --- OpenAI adapter -------------------------------------------------------------------------------


def _client(handler: httpx.MockTransport) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=handler)


async def test_openai_adapter_maps_scores_and_sends_the_key() -> None:
    seen: list[httpx.Request] = []

    def handle(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        body = json.loads(req.content)
        results = [
            {"flagged": t == "bad", "category_scores": {"hate": 0.9 if t == "bad" else 0.0}}
            for t in body["input"]
        ]
        return httpx.Response(200, json={"results": results}, headers={"x-request-id": "req_1"})

    async with _client(httpx.MockTransport(handle)) as http:
        res = await OpenAIModerator(http, "sk-x").moderate(
            model="omni-moderation-latest", texts=["ok", "bad"]
        )
    assert [r.flagged for r in res.results] == [False, True]
    assert res.results[1].categories == {"hate": 0.9}
    assert res.usage.request_id == "req_1" and res.usage.input_tokens == 0
    assert seen[0].headers["authorization"] == "Bearer sk-x"
    sent = json.loads(seen[0].content)
    assert sent == {"model": "omni-moderation-latest", "input": ["ok", "bad"]}


@pytest.mark.parametrize(
    ("status", "exc"), [(401, NotBilled), (429, NotBilled), (500, RuntimeError)]
)
async def test_openai_adapter_errors(status: int, exc: type[Exception]) -> None:
    handler = httpx.MockTransport(lambda _: httpx.Response(status, json={"error": "secret input"}))
    async with _client(handler) as http:
        with pytest.raises(exc) as info:
            await OpenAIModerator(http, "sk-x").moderate(model="m", texts=["x"])
    assert "secret input" not in str(info.value)


async def test_openai_adapter_connect_error_is_not_billed() -> None:
    def boom(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("no route", request=req)

    async with _client(httpx.MockTransport(boom)) as http:
        with pytest.raises(NotBilled):
            await OpenAIModerator(http, "sk-x").moderate(model="m", texts=["x"])


# --- flow through the guarded facade ------------------------------------------------------------


def fake_ai(ledger: FakeLedger) -> AI:
    return build_ai(make_settings(ai_mode="fake"), ledger, ModelRouter.load(), fake_adapters())


@pytest.mark.parametrize(
    ("body", "status"),
    [
        ("Mia opens the hatch", "accepted"),
        ("Bolt says fake-review", "needs_review"),
        ("this is fake-reject", "rejected"),
    ],
)
async def test_moderate_idea_through_the_guard(body: str, status: str) -> None:
    ledger = FakeLedger()
    rid = uuid.uuid4()
    v = await moderate_idea(fake_ai(ledger), body, round_id=rid)
    assert v.status == status and v.moderated
    [call] = ledger.reserved
    assert (call["task"], call["round_id"], call["estimate_usd"]) == ("moderation", rid, Decimal(0))
    assert ledger.settled[1].cost_usd == 0


@pytest.mark.parametrize("code", ["ai_disabled", "daily_budget_exhausted"])
async def test_ai_unavailable_defers_instead_of_refusing(code: str) -> None:
    ledger = FakeLedger()
    ledger.refuse = code  # type: ignore[assignment]
    v = await moderate_idea(fake_ai(ledger), "Mia opens the hatch")
    assert v == Verdict(status="needs_review", record={"pending": code}, moderated=False)


async def test_provider_error_defers_too() -> None:
    class Down:
        async def moderate(self, **_: object) -> None:
            raise RuntimeError("openai 503")

    import dataclasses

    ledger = FakeLedger()
    adapters = dataclasses.replace(fake_adapters(), moderator=Down())  # type: ignore[arg-type]
    ai = build_ai(make_settings(ai_mode="fake"), ledger, ModelRouter.load(), adapters)
    v = await moderate_idea(ai, "Mia opens the hatch")
    assert (v.status, v.moderated, v.record) == ("needs_review", False, {"pending": "error"})


class FakeStore:
    def __init__(self, ideas: list[PendingIdea]) -> None:
        self.ideas = ideas
        self.verdicts: dict[uuid.UUID, Verdict] = {}

    async def pending_moderation(
        self, limit: int, round_id: uuid.UUID | None = None
    ) -> list[PendingIdea]:
        return [i for i in self.ideas if i.id not in self.verdicts][:limit]

    async def record_verdict(self, submission_id: uuid.UUID, verdict: Verdict) -> bool:
        self.verdicts[submission_id] = verdict
        return True


def _idea(body: str) -> PendingIdea:
    return PendingIdea(id=uuid.uuid4(), round_id=uuid.uuid4(), body=body)


async def test_moderate_pending_in_batches() -> None:
    bodies = ["fine idea"] * (BATCH + 3) + ["fake-review here", "fake-reject here"]
    store, ledger = FakeStore([_idea(b) for b in bodies]), FakeLedger()
    run = await moderate_pending(fake_ai(ledger), store)
    assert (run.checked, run.accepted, run.needs_review, run.rejected, run.stopped) == (
        BATCH + 5,
        BATCH + 3,
        1,
        1,
        None,
    )
    assert len(ledger.reserved) == 2  # two batched calls, both logged
    assert all(v.moderated for v in store.verdicts.values())


async def test_moderate_pending_stops_while_ai_is_off() -> None:
    store, ledger = FakeStore([_idea("fine idea")]), FakeLedger()
    ledger.refuse = "ai_disabled"
    run = await moderate_pending(fake_ai(ledger), store)
    assert (run.checked, run.stopped) == (0, "ai_disabled")
    assert store.verdicts == {}
