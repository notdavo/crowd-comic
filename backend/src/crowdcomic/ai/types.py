"""Provider-neutral AI interfaces (V6, #74). Adapters (fake now, Anthropic/OpenAI later) implement
these; the pipeline never calls an adapter directly, only `crowdcomic.ai.service.AI`, which wraps
every call in the budget guard."""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Protocol


@dataclass(frozen=True)
class Usage:
    """What a provider reported for one call. Turned into dollars by the pricing table."""

    input_tokens: int = 0
    output_tokens: int = 0
    images: int = 0
    request_id: str | None = None


@dataclass(frozen=True)
class TextResult:
    text: str
    usage: Usage


@dataclass(frozen=True)
class EmbedResult:
    vectors: list[list[float]]
    usage: Usage


@dataclass(frozen=True)
class Moderation:
    flagged: bool
    categories: dict[str, float] = field(default_factory=dict)


@dataclass(frozen=True)
class ModerationResult:
    results: list[Moderation]
    usage: Usage


@dataclass(frozen=True)
class ImageResult:
    png: bytes
    usage: Usage


class NotBilled(Exception):
    """Raised by an adapter when the provider certainly did not charge (e.g. a 400 before any
    generation). The guard then releases the reservation; any other error keeps it counted."""


class TextModel(Protocol):
    async def complete(
        self, *, model: str, system: str, prompt: str, max_tokens: int
    ) -> TextResult: ...


class Embedder(Protocol):
    async def embed(self, *, model: str, texts: Sequence[str]) -> EmbedResult: ...


class Moderator(Protocol):
    async def moderate(self, *, model: str, texts: Sequence[str]) -> ModerationResult: ...


class ImageModel(Protocol):
    async def generate(
        self,
        *,
        model: str,
        prompt: str,
        size: str,
        quality: str,
        references: Sequence[bytes] = (),
    ) -> ImageResult: ...
