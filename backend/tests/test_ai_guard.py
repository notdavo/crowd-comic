"""Router, pricing, fakes and the budget guard, without a database (V6, #74)."""

import dataclasses
from decimal import Decimal
from typing import Any

import pytest

from crowdcomic.ai.router import ModelRouter, UnknownTask, tokens_upper_bound
from crowdcomic.ai.service import AI, fake_adapters
from crowdcomic.ai.types import NotBilled, TextResult, Usage
from crowdcomic.budget.guard import BudgetGuard, ai_status
from crowdcomic.budget.ledger import BudgetRefused, BudgetState
from tests.conftest import FakeLedger


def mini_router(**overrides: Any) -> ModelRouter:
    raw: dict[str, Any] = {
        "tasks": {
            "script": {"kind": "text", "provider": "anthropic", "model": "m", "max_tokens": 1000},
            "img": {"kind": "image", "provider": "o", "model": "i", "size": "s", "quality": "q"},
            "mod": {"kind": "moderation", "provider": "openai", "model": "free"},
        },
        "pricing": {
            "m": {"input_per_mtok": 2, "output_per_mtok": 10},
            "i": {"per_image": 0.25},
            "free": {},
        },
    }
    raw.update(overrides)
    return ModelRouter.from_dict(raw)


def test_shipped_models_yaml_loads_and_prices_every_task() -> None:
    r = ModelRouter.load()
    assert {"moderation", "embedding", "narrative_script", "panel_image"} <= set(r.tasks)
    assert r.route("narrative_script", "text").model == "claude-sonnet-5-5"
    assert r.route("panel_image", "image").model == "gpt-image-2"
    # A whole page's worst case must fit today's default $1 budget.
    assert r.largest_step_estimate() <= Decimal("0.5")


def test_unpriced_model_is_refused() -> None:
    with pytest.raises(ValueError, match="no price"):
        mini_router(pricing={"i": {"per_image": 1}, "free": {}})


def test_text_task_needs_max_tokens() -> None:
    tasks = {"t": {"kind": "text", "provider": "a", "model": "free"}}
    with pytest.raises(ValueError, match="max_tokens"):
        mini_router(tasks=tasks)


def test_route_checks_kind() -> None:
    r = mini_router()
    with pytest.raises(UnknownTask):
        r.route("script", "image")
    with pytest.raises(UnknownTask):
        r.route("nope", "text")


def test_estimates_are_worst_case() -> None:
    r = mini_router()
    route = r.route("script", "text")
    prompt = "word " * 400  # 2000 bytes
    est = r.estimate_text(route, system="", prompt=prompt)
    # >= any plausible real cost: input upper bound + full max_tokens of output
    realistic = r.cost(route, Usage(input_tokens=600, output_tokens=1000))
    assert est >= realistic
    assert est == (tokens_upper_bound(["", prompt]) * 2 + 1000 * 10) / Decimal(1_000_000)
    assert r.estimate_image(r.route("img", "image")) == Decimal("0.25")


def test_cost_from_usage() -> None:
    r = mini_router()
    usage = Usage(input_tokens=1_000_000, output_tokens=100_000)
    assert r.cost(r.route("script", "text"), usage) == Decimal(3)
    assert r.cost(r.route("img", "image"), Usage(images=2)) == Decimal("0.5")


async def ok_call() -> tuple[str, Usage]:
    return "done", Usage(input_tokens=100, output_tokens=50, request_id="req-1")


async def test_guard_reserves_then_settles_real_cost() -> None:
    ledger, r = FakeLedger(), mini_router()
    guard = BudgetGuard(ledger, r)
    route = r.route("script", "text")
    out = await guard.run(route, Decimal("0.02"), ok_call)
    assert out == "done"
    assert ledger.reserved[0]["estimate_usd"] == Decimal("0.02")
    assert ledger.reserved[0]["provider"] == "anthropic"
    s = ledger.settled[1]
    assert s.cost_usd == r.cost(route, Usage(input_tokens=100, output_tokens=50))
    assert (s.input_tokens, s.output_tokens, s.request_id, s.error) == (100, 50, "req-1", None)


async def test_refused_reservation_never_calls_the_provider() -> None:
    ledger, r = FakeLedger(), mini_router()
    ledger.refuse = "ai_disabled"
    called = False

    async def call() -> tuple[str, Usage]:
        nonlocal called
        called = True
        return "x", Usage()

    with pytest.raises(BudgetRefused) as exc:
        await BudgetGuard(ledger, r).run(r.route("script", "text"), Decimal(1), call)
    assert exc.value.code == "ai_disabled"
    assert not called


async def test_not_billed_releases() -> None:
    ledger, r = FakeLedger(), mini_router()

    async def call() -> tuple[str, Usage]:
        raise NotBilled("400 bad request")

    with pytest.raises(NotBilled):
        await BudgetGuard(ledger, r).run(r.route("script", "text"), Decimal("0.1"), call)
    assert 1 in ledger.released and not ledger.settled


async def test_unknown_failure_counts_the_full_estimate() -> None:
    ledger, r = FakeLedger(), mini_router()

    async def call() -> tuple[str, Usage]:
        raise TimeoutError

    with pytest.raises(TimeoutError):
        await BudgetGuard(ledger, r).run(r.route("script", "text"), Decimal("0.1"), call)
    assert ledger.settled[1].cost_usd == Decimal("0.1")
    assert ledger.settled[1].error == "TimeoutError"
    assert not ledger.released


async def test_result_survives_a_failed_settle() -> None:
    ledger, r = FakeLedger(), mini_router()
    ledger.fail_settle = True
    out = await BudgetGuard(ledger, r).run(r.route("script", "text"), Decimal(1), ok_call)
    assert out == "done"


async def test_ai_facade_goes_through_the_guard_with_fakes() -> None:
    ledger, r = FakeLedger(), ModelRouter.load()
    ai = AI(r, BudgetGuard(ledger, r, provider_label="fake"), fake_adapters())
    text = await ai.complete("narrative_script", system="sys", prompt="Mia opens the hatch")
    vecs = await ai.embed("embedding", ["a", "b"])
    mods = await ai.moderate("moderation", ["fine", "this is fake-flag text"])
    png = await ai.image("panel_image", "a robot")
    assert text.startswith("[fake claude-sonnet-5-5]")
    assert len(vecs) == 2 and len(vecs[0]) == 1536
    assert [m.flagged for m in mods] == [False, True]
    assert png.startswith(b"\x89PNG")
    assert [c["task"] for c in ledger.reserved] == [
        "narrative_script",
        "embedding",
        "moderation",
        "panel_image",
    ]
    assert {c["provider"] for c in ledger.reserved} == {"fake"}
    assert ledger.settled[4].cost_usd == Decimal("0.25")  # one image at the table price
    assert len(ledger.settled) == 4


async def test_ai_facade_refused_when_paused() -> None:
    ledger, r = FakeLedger(), ModelRouter.load()
    ledger.refuse = "daily_budget_exhausted"

    class Boom:
        async def complete(self, **_: Any) -> TextResult:
            raise AssertionError("adapter must not be called")

    ai = AI(r, BudgetGuard(ledger, r), dataclasses.replace(fake_adapters(), text=Boom()))
    with pytest.raises(BudgetRefused):
        await ai.complete("cluster_label", system="", prompt="x")


def _state(**kw: Any) -> BudgetState:
    base: dict[str, Any] = {
        "ai_enabled": True,
        "daily_limit": Decimal(1),
        "daily_used": Decimal(0),
        "comic_id": None,
        "comic_limit": None,
        "comic_used": Decimal(0),
    }
    return BudgetState(**(base | kw))


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        (_state(), "ok"),
        (_state(ai_enabled=False), "paused"),
        (_state(daily_used=Decimal("0.80")), "budget_exhausted"),
        (_state(comic_limit=Decimal(8), comic_used=Decimal("7.9")), "budget_exhausted"),
        (_state(comic_limit=Decimal(8), comic_used=Decimal(1)), "ok"),
    ],
)
def test_ai_status(state: BudgetState, expected: str) -> None:
    assert ai_status(state, Decimal("0.25")) == expected


async def test_fake_mode_logs_every_call_at_zero_dollars() -> None:
    """AI_MODE=fake keeps the guard flow (kill switch, ledger rows) but never spends budget."""
    from crowdcomic.ai.service import build_ai
    from tests.conftest import make_settings

    ledger, r = FakeLedger(), ModelRouter.load()
    ai = build_ai(make_settings(ai_mode="fake"), ledger, r, fake_adapters())
    await ai.complete("narrative_script", system="sys", prompt="Mia opens the hatch")
    await ai.image("panel_image", "a robot")
    assert [c["estimate_usd"] for c in ledger.reserved] == [Decimal(0), Decimal(0)]
    assert {s.cost_usd for s in ledger.settled.values()} == {Decimal(0)}
    assert ledger.settled[1].output_tokens  # usage is still recorded
    assert {c["provider"] for c in ledger.reserved} == {"fake"}

    ledger.refuse = "ai_disabled"  # the kill switch still stops fake calls
    with pytest.raises(BudgetRefused):
        await ai.moderate("moderation", ["x"])


async def test_real_mode_without_an_adapter_is_released_not_billed() -> None:
    import httpx

    from crowdcomic.ai.service import build_ai, real_adapters
    from tests.conftest import make_settings

    settings = make_settings(ai_mode="real", openai_api_key="sk-test", anthropic_api_key="k")
    async with httpx.AsyncClient() as http:
        adapters = real_adapters(settings, http)
    ledger, r = FakeLedger(), ModelRouter.load()
    ai = build_ai(settings, ledger, r, adapters)
    with pytest.raises(NotBilled):  # images arrive with V10
        await ai.image("panel_image", "x")
    assert ledger.reserved[0]["provider"] == "openai"
    assert ledger.reserved[0]["estimate_usd"] > 0  # real mode reserves real money
    assert 1 in ledger.released and ledger.settled == {}


def test_real_mode_needs_the_openai_key() -> None:
    import httpx

    from crowdcomic.ai.service import real_adapters
    from tests.conftest import make_settings

    with pytest.raises(ValueError, match="OPENAI_API_KEY"):
        real_adapters(make_settings(ai_mode="real"), httpx.AsyncClient())
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        real_adapters(make_settings(ai_mode="real", openai_api_key="sk"), httpx.AsyncClient())
