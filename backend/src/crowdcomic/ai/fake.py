"""Deterministic $0 adapters for tests and dev (AI_MODE=fake). They report plausible usage so the
budget guard and ledger are exercised exactly as with real providers."""

import hashlib
import io
import struct
import zlib
from collections.abc import Sequence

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


def _digest(text: str) -> bytes:
    return hashlib.sha256(text.encode()).digest()


class FakeText:
    async def complete(
        self, *, model: str, system: str, prompt: str, max_tokens: int
    ) -> TextResult:
        text = f"[fake {model}] {prompt[:200]}"
        out = min(max_tokens, tokens_upper_bound([text]))
        usage = Usage(input_tokens=tokens_upper_bound([system, prompt]) // 2, output_tokens=out)
        return TextResult(text=text, usage=usage)


class FakeEmbedder:
    async def embed(self, *, model: str, texts: Sequence[str]) -> EmbedResult:
        vectors = []
        for t in texts:
            seed = _digest(t)
            raw = [(seed[i % 32] - 127.5) / 127.5 for i in range(FAKE_EMBED_DIM)]
            norm = sum(x * x for x in raw) ** 0.5 or 1.0
            vectors.append([x / norm for x in raw])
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
