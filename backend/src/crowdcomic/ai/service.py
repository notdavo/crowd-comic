"""The one entry point for AI calls (V6, #74). Every method routes the task through
config/models.yaml, reserves the worst case with the budget guard, and only then calls the
adapter. Adapters are never handed out, so there is no unguarded path to a paid call."""

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Never, cast

import httpx

from crowdcomic.ai.fake import FakeEmbedder, FakeImage, FakeModerator, FakeText
from crowdcomic.ai.openai_moderation import OpenAIModerator
from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.types import (
    Embedder,
    ImageModel,
    Moderation,
    Moderator,
    NotBilled,
    TextModel,
    Usage,
)
from crowdcomic.budget.guard import BudgetGuard
from crowdcomic.budget.ledger import BudgetLedger
from crowdcomic.settings import Settings


@dataclass(frozen=True)
class Adapters:
    text: TextModel
    embedder: Embedder
    moderator: Moderator
    image: ImageModel


def fake_adapters() -> Adapters:
    return Adapters(FakeText(), FakeEmbedder(), FakeModerator(), FakeImage())


class AI:
    def __init__(self, router: ModelRouter, guard: BudgetGuard, adapters: Adapters) -> None:
        self._router = router
        self._guard = guard
        self._a = adapters

    async def complete(
        self,
        task: str,
        *,
        system: str,
        prompt: str,
        comic_id: uuid.UUID | None = None,
        round_id: uuid.UUID | None = None,
    ) -> str:
        r = self._router.route(task, "text")

        async def call() -> tuple[str, Usage]:
            res = await self._a.text.complete(
                model=r.model, system=system, prompt=prompt, max_tokens=r.max_tokens
            )
            return res.text, res.usage

        est = self._router.estimate_text(r, system=system, prompt=prompt)
        return await self._guard.run(r, est, call, comic_id=comic_id, round_id=round_id)

    async def embed(
        self, task: str, texts: Sequence[str], *, round_id: uuid.UUID | None = None
    ) -> list[list[float]]:
        r = self._router.route(task, "embedding")

        async def call() -> tuple[list[list[float]], Usage]:
            res = await self._a.embedder.embed(model=r.model, texts=texts)
            return res.vectors, res.usage

        est = self._router.estimate_inputs(r, texts)
        return await self._guard.run(r, est, call, round_id=round_id)

    async def moderate(
        self, task: str, texts: Sequence[str], *, round_id: uuid.UUID | None = None
    ) -> list[Moderation]:
        r = self._router.route(task, "moderation")

        async def call() -> tuple[list[Moderation], Usage]:
            res = await self._a.moderator.moderate(model=r.model, texts=texts)
            return res.results, res.usage

        est = self._router.estimate_inputs(r, texts)
        return await self._guard.run(r, est, call, round_id=round_id)

    async def image(
        self,
        task: str,
        prompt: str,
        *,
        references: Sequence[bytes] = (),
        comic_id: uuid.UUID | None = None,
        round_id: uuid.UUID | None = None,
    ) -> bytes:
        r = self._router.route(task, "image")

        async def call() -> tuple[bytes, Usage]:
            res = await self._a.image.generate(
                model=r.model, prompt=prompt, size=r.size, quality=r.quality, references=references
            )
            return res.png, res.usage

        est = self._router.estimate_image(r)
        return await self._guard.run(r, est, call, comic_id=comic_id, round_id=round_id)


class _Unavailable:
    """Stands in for a provider whose real adapter isn't built yet (AI_MODE=real). Refuses before
    any request, so the guard releases the reservation and nothing is billed."""

    def __init__(self, kind: str) -> None:
        self._kind = kind

    async def _refuse(self, **_: object) -> Never:
        raise NotBilled(f"no real {self._kind} adapter yet")

    complete = embed = moderate = generate = _refuse


def real_adapters(settings: Settings, http: httpx.AsyncClient) -> Adapters:
    """Real providers. V7 adds OpenAI moderation; the rest arrive with the slices that use them."""
    if settings.openai_api_key is None:
        raise ValueError("AI_MODE=real needs OPENAI_API_KEY")
    moderator = OpenAIModerator(http, settings.openai_api_key.get_secret_value())
    return Adapters(
        text=cast(TextModel, _Unavailable("text")),
        embedder=cast(Embedder, _Unavailable("embedding")),
        moderator=moderator,
        image=cast(ImageModel, _Unavailable("image")),
    )


def build_ai(
    settings: Settings, ledger: BudgetLedger, router: ModelRouter, adapters: Adapters
) -> AI:
    """Fake mode keeps the whole guard flow (kill switch, ledger rows) but prices every call at
    $0, so fake demos never use the real daily budget."""
    if settings.ai_mode == "fake":
        return AI(router, BudgetGuard(ledger, router, provider_label="fake", free=True), adapters)
    return AI(router, BudgetGuard(ledger, router), adapters)
