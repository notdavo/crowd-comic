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
# Words that make the fake moderator flag a text, so tests can exercise the reject path.
FAKE_FLAG_WORDS = ("fake-flag",)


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


class FakeModerator:
    async def moderate(self, *, model: str, texts: Sequence[str]) -> ModerationResult:
        results = [Moderation(flagged=any(w in t.lower() for w in FAKE_FLAG_WORDS)) for t in texts]
        return ModerationResult(results=results, usage=Usage())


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
