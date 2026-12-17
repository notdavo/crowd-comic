"""Task router + pricing from config/models.yaml (V6, #74).

`estimate_*` give the worst case a call can cost, which is what the budget guard reserves;
`cost` turns what the provider reported into dollars for settling."""

import math
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from importlib.resources import files
from typing import Any, Literal, cast

import yaml

from crowdcomic.ai.types import Usage

Kind = Literal["text", "embedding", "moderation", "image"]
_KINDS: tuple[Kind, ...] = ("text", "embedding", "moderation", "image")
_MTOK = Decimal(1_000_000)


@dataclass(frozen=True)
class Price:
    input_per_mtok: Decimal = Decimal(0)
    output_per_mtok: Decimal = Decimal(0)
    per_image: Decimal = Decimal(0)  # image tasks: the ceiling reserved per image
    image_input_per_mtok: Decimal = Decimal(0)


@dataclass(frozen=True)
class Route:
    task: str
    kind: Kind
    provider: str
    model: str
    price: Price
    max_tokens: int = 0
    size: str = ""
    quality: str = ""
    effort: str | None = None  # text tasks: thinking depth (low | medium | high); None = default


class UnknownTask(KeyError):
    pass


def tokens_upper_bound(texts: Iterable[str]) -> int:
    """A safe over-estimate of input tokens: real tokenizers average 3-4 characters per token,
    so half the UTF-8 byte count (plus a little per text) never comes in under."""
    return sum(math.ceil(len(t.encode()) / 2) + 8 for t in texts)


def _dec(value: Any) -> Decimal:
    d = Decimal(str(value))
    if d < 0:
        raise ValueError("prices can't be negative")
    return d


class ModelRouter:
    def __init__(self, routes: dict[str, Route]) -> None:
        self._routes = routes

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "ModelRouter":
        pricing: dict[str, Any] = raw.get("pricing") or {}
        routes: dict[str, Route] = {}
        for task, spec in (raw.get("tasks") or {}).items():
            kind = spec["kind"]
            if kind not in _KINDS:
                raise ValueError(f"task {task}: unknown kind {kind!r}")
            model = spec["model"]
            if model not in pricing:
                raise ValueError(f"task {task}: model {model!r} has no price")
            p = pricing[model] or {}
            price = Price(
                input_per_mtok=_dec(p.get("input_per_mtok", 0)),
                output_per_mtok=_dec(p.get("output_per_mtok", 0)),
                per_image=_dec(p.get("per_image", 0)),
                image_input_per_mtok=_dec(p.get("image_input_per_mtok", 0)),
            )
            max_tokens = int(spec.get("max_tokens", 0))
            if kind == "text" and max_tokens <= 0:
                raise ValueError(f"task {task}: text tasks need max_tokens")
            if kind == "image" and not (spec.get("size") and spec.get("quality")):
                raise ValueError(f"task {task}: image tasks need size and quality")
            routes[task] = Route(
                task=task,
                kind=cast(Kind, kind),
                provider=str(spec["provider"]),
                model=str(model),
                price=price,
                max_tokens=max_tokens,
                size=str(spec.get("size", "")),
                quality=str(spec.get("quality", "")),
                effort=str(spec["effort"]) if spec.get("effort") else None,
            )
        return cls(routes)

    @classmethod
    def load(cls) -> "ModelRouter":
        text = files("crowdcomic.config").joinpath("models.yaml").read_text(encoding="utf-8")
        return cls.from_dict(yaml.safe_load(text))

    def route(self, task: str, kind: Kind) -> Route:
        r = self._routes.get(task)
        if r is None:
            raise UnknownTask(task)
        if r.kind != kind:
            raise UnknownTask(f"{task} is a {r.kind} task, not {kind}")
        return r

    @property
    def tasks(self) -> list[str]:
        return sorted(self._routes)

    # --- worst-case estimates (what gets reserved) ---------------------------------------------

    @staticmethod
    def estimate_text(r: Route, *, system: str, prompt: str) -> Decimal:
        tin = tokens_upper_bound([system, prompt])
        return (tin * r.price.input_per_mtok + r.max_tokens * r.price.output_per_mtok) / _MTOK

    @staticmethod
    def estimate_inputs(r: Route, texts: Iterable[str]) -> Decimal:
        return tokens_upper_bound(texts) * r.price.input_per_mtok / _MTOK

    @staticmethod
    def estimate_image(r: Route, n: int = 1) -> Decimal:
        return n * r.price.per_image

    def largest_step_estimate(self) -> Decimal:
        """The most one typical call can reserve: an image, or a text call with a ~10K-token
        prompt. Below this much budget left, the next page can't be made today."""
        biggest = Decimal(0)
        for r in self._routes.values():
            if r.kind == "image":
                est = self.estimate_image(r)
            elif r.kind == "text":
                tin, tout = 10_000 * r.price.input_per_mtok, r.max_tokens * r.price.output_per_mtok
                est = (tin + tout) / _MTOK
            else:
                continue
            biggest = max(biggest, est)
        return biggest

    # --- real cost (what gets settled) ---------------------------------------------------------

    @staticmethod
    def cost(r: Route, usage: Usage) -> Decimal:
        """Token-priced when the provider reported tokens (image models too: text in, image in,
        image out); an image call without token counts is booked at the per-image ceiling."""
        p = r.price
        if usage.images and not (usage.input_tokens or usage.output_tokens):
            return usage.images * p.per_image
        return (
            usage.input_tokens * p.input_per_mtok
            + usage.image_input_tokens * p.image_input_per_mtok
            + usage.output_tokens * p.output_per_mtok
        ) / _MTOK
