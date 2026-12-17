"""Deterministic $0 adapters for tests and dev (AI_MODE=fake). They report plausible usage so the
budget guard and ledger are exercised exactly as with real providers."""

import hashlib
import io
import json
import re
import struct
import zlib
from collections.abc import Callable, Sequence
from typing import Any

from crowdcomic.ai.router import tokens_upper_bound
from crowdcomic.ai.types import (
    EmbedResult,
    ImageResult,
    Moderation,
    ModerationResult,
    TextResult,
    Usage,
)

FAKE_EMBED_DIM = 1536
# Words that steer the fake moderator, so tests and demos can exercise every path at $0:
# a clear violation (rejected) and a borderline score (needs_review).
FAKE_REJECT_WORDS = ("fake-flag", "fake-reject")
FAKE_REVIEW_WORDS = ("fake-review",)
# The fake borderline reviewer (V9) turns these down; everything else in review passes.
FAKE_HARM_WORDS = ("fake-harm", *FAKE_REJECT_WORDS)

# Prompt shapes the pipeline uses (crowdcomic.pipeline.review / labels): one idea per line as
# "[n] text", and groups introduced by "Group n:".
_IDEA_LINE = re.compile(r"^\[(\d+)\] (.*)$", re.MULTILINE)
_GROUP = re.compile(r"^Group (\d+):\s*$", re.MULTILINE)


def _digest(text: str) -> bytes:
    return hashlib.sha256(text.encode()).digest()


def _fake_review(prompt: str) -> dict[str, Any]:
    verdicts = []
    for n, text in _IDEA_LINE.findall(prompt):
        harmful = any(w in text.lower() for w in FAKE_HARM_WORDS)
        verdicts.append(
            {
                "idea": int(n),
                "decision": "reject" if harmful else "accept",
                "reason": "other" if harmful else "none",
            }
        )
    return {"verdicts": verdicts}


def _fake_labels(prompt: str) -> dict[str, Any]:
    labels = []
    marks = list(_GROUP.finditer(prompt))
    for i, m in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(prompt)
        lines = prompt[m.end() : end].splitlines()
        first = next((ln[2:] for ln in lines if ln.startswith("- ")), "")
        words = " ".join(first.split()[:6]) or "an idea"
        labels.append({"group": int(m.group(1)), "label": f"Fake label: {words}"})
    return {"labels": labels}


# Structured answers by schema title, so the pipeline's parsing runs for real at $0.
FAKE_RESPONDERS: dict[str, Callable[[str], dict[str, Any]]] = {
    "borderline_review": _fake_review,
    "cluster_labels": _fake_labels,
}


class FakeText:
    async def complete(
        self,
        *,
        model: str,
        system: str,
        prompt: str,
        max_tokens: int,
        schema: dict[str, Any] | None = None,
        effort: str | None = None,
    ) -> TextResult:
        responder = FAKE_RESPONDERS.get(str((schema or {}).get("title", "")))
        if schema is not None and responder is not None:
            text = json.dumps(responder(prompt))
        else:
            text = f"[fake {model}] {prompt[:200]}"
        out = min(max_tokens, tokens_upper_bound([text]))
        usage = Usage(input_tokens=tokens_upper_bound([system, prompt]) // 2, output_tokens=out)
        return TextResult(text=text, usage=usage)


_WORD = re.compile(r"[a-z0-9]+")
# Too common to say anything about an idea: left out so unrelated ideas stay far apart.
_STOP = frozenset(
    "a an and are at be but by for from has he her his in is it its of on or she so that the "
    "their them then they this to was with".split()
)


def _bag_of_words(text: str) -> list[float]:
    """A crude, deterministic 'meaning': each word lights up one hashed dimension. Ideas that
    share words come out similar, so fake clustering groups them like real embeddings would."""
    vec = [0.0] * FAKE_EMBED_DIM
    for word in _WORD.findall(text.lower()):
        if word in _STOP:
            continue
        d = _digest(word)
        vec[int.from_bytes(d[:4], "big") % FAKE_EMBED_DIM] += 1.0
    norm = sum(x * x for x in vec) ** 0.5
    if norm == 0:  # no content words: a fixed, unique-ish direction
        vec[int.from_bytes(_digest(text)[:4], "big") % FAKE_EMBED_DIM] = 1.0
        return vec
    return [x / norm for x in vec]


class FakeEmbedder:
    async def embed(self, *, model: str, texts: Sequence[str]) -> EmbedResult:
        vectors = [_bag_of_words(t) for t in texts]
        return EmbedResult(vectors=vectors, usage=Usage(input_tokens=tokens_upper_bound(texts)))


def _fake_scores(text: str) -> Moderation:
    t = text.lower()
    if any(w in t for w in FAKE_REJECT_WORDS):
        return Moderation(flagged=True, categories={"hate": 0.99, "violence": 0.2})
    if any(w in t for w in FAKE_REVIEW_WORDS):
        return Moderation(flagged=True, categories={"harassment/threatening": 0.7})
    return Moderation(flagged=False, categories={"violence": 0.02})


class FakeModerator:
    async def moderate(self, *, model: str, texts: Sequence[str]) -> ModerationResult:
        return ModerationResult(results=[_fake_scores(t) for t in texts], usage=Usage())


def _tiny_png(rgb: tuple[int, int, int]) -> bytes:
    """A valid 8x8 single-color PNG, built without Pillow."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    w = h = 8
    rows = b"".join(b"\x00" + bytes(rgb) * w for _ in range(h))
    out = io.BytesIO()
    out.write(b"\x89PNG\r\n\x1a\n")
    out.write(chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)))
    out.write(chunk(b"IDAT", zlib.compress(rows)))
    out.write(chunk(b"IEND", b""))
    return out.getvalue()


class FakeImage:
    async def generate(
        self,
        *,
        model: str,
        prompt: str,
        size: str,
        quality: str,
        references: Sequence[bytes] = (),
    ) -> ImageResult:
        d = _digest(prompt)
        return ImageResult(png=_tiny_png((d[0], d[1], d[2])), usage=Usage(images=1))
