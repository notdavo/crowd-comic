"""The one entry point for AI calls (V6, #74). Every method routes the task through
config/models.yaml, reserves the worst case with the budget guard, and only then calls the
adapter. Adapters are never handed out, so there is no unguarded path to a paid call."""

import json
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any, Never, cast

import httpx

from crowdcomic.ai.anthropic_text import AnthropicText
from crowdcomic.ai.fake import FakeEmbedder, FakeImage, FakeModerator, FakeText
from crowdcomic.ai.openai_embeddings import OpenAIEmbedder
from crowdcomic.ai.openai_moderation import OpenAIModerator
from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.types import (
    Embedder,
    ImageModel,
    ModelRefused,
    Moderation,
    Moderator,
    NotBilled,
    OutputTruncated,
    TextModel,
    TextResult,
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
        schema: dict[str, Any] | None = None,
    ) -> str:
        """Text from a text task. Raises ModelRefused / OutputTruncated (after settling the
        usage) when the model declined or ran out of tokens."""
        r = self._router.route(task, "text")

        async def call() -> tuple[TextResult, Usage]:
            res = await self._a.text.complete(
                model=r.model,
                system=system,
                prompt=prompt,
                max_tokens=r.max_tokens,
                schema=schema,
                effort=r.effort,
            )
            return res, res.usage

        est = self._router.estimate_text(r, system=system, prompt=prompt)
        res = await self._guard.run(r, est, call, comic_id=comic_id, round_id=round_id)
        if res.stop_reason == "refusal":
            raise ModelRefused(task)
        if res.stop_reason == "max_tokens":
            raise OutputTruncated(task)
        return res.text

    async def complete_json(
        self,
        task: str,
        *,
        system: str,
        prompt: str,
        schema: dict[str, Any],
        comic_id: uuid.UUID | None = None,
        round_id: uuid.UUID | None = None,
    ) -> dict[str, Any]:
        """A JSON object matching `schema` (structured output). The caller still validates the
        content: the schema fixes the shape, not whether the values make sense."""
        text = await self.complete(
            task, system=system, prompt=prompt, schema=schema, comic_id=comic_id, round_id=round_id
        )
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError(f"{task}: expected a JSON object")
        return data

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
    """Real providers: OpenAI moderation (V7), OpenAI embeddings + Anthropic text (V9). Images
    arrive with V10. Both keys are required, so a half-configured deploy fails at startup."""
    if settings.openai_api_key is None:
        raise ValueError("AI_MODE=real needs OPENAI_API_KEY")
    if settings.anthropic_api_key is None:
        raise ValueError("AI_MODE=real needs ANTHROPIC_API_KEY")
    openai_key = settings.openai_api_key.get_secret_value()
    return Adapters(
        text=AnthropicText(settings.anthropic_api_key.get_secret_value()),
        embedder=OpenAIEmbedder(http, openai_key),
        moderator=OpenAIModerator(http, openai_key),
        image=cast(ImageModel, _Unavailable("image")),
    )


@asynccontextmanager
async def open_adapters(settings: Settings) -> AsyncIterator[Adapters]:
    """The adapters for AI_MODE (fakes, or real providers with their HTTP clients), closed on
    exit. Used by the app's lifespan and the pipeline CLI."""
    if settings.ai_mode == "fake":
        yield fake_adapters()
        return
    async with httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=5.0)) as http:
        adapters = real_adapters(settings, http)
        try:
            yield adapters
        finally:
            if isinstance(adapters.text, AnthropicText):
                await adapters.text.aclose()


def build_ai(
    settings: Settings, ledger: BudgetLedger, router: ModelRouter, adapters: Adapters
) -> AI:
    """Fake mode keeps the whole guard flow (kill switch, ledger rows) but prices every call at
    $0, so fake demos never use the real daily budget."""
    if settings.ai_mode == "fake":
        return AI(router, BudgetGuard(ledger, router, provider_label="fake", free=True), adapters)
    return AI(router, BudgetGuard(ledger, router), adapters)
