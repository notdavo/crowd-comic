"""Deterministic $0 adapters for tests and dev (AI_MODE=fake). They report plausible usage so the
budget guard and ledger are exercised exactly as with real providers."""

import hashlib
import json
import re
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
# crowdcomic.pipeline.script: cast lines, the crowd's choice and the page being written.
_CAST = re.compile(r"^- ([^:\n]{1,40}): ", re.MULTILINE)
_CHOICE = re.compile(r"^The crowd's choice, suggested by \d+ \w+: (.*)$", re.MULTILINE)
_PAGE = re.compile(r"^Write page (\d+)\.$", re.MULTILINE)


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


def _fake_script(prompt: str) -> dict[str, Any]:
    """A plain but valid 3-panel page that acts out the crowd's choice with the cast."""
    cast_block = prompt.split("<cast>", 1)[-1].split("</cast>", 1)[0]
    names = _CAST.findall(cast_block) or ["Someone"]
    choice = _CHOICE.search(prompt)
    idea = " ".join((choice.group(1) if choice else "something happens").split()[:12])
    page = _PAGE.search(prompt)
    n = page.group(1) if page else "?"
    a, b = names[0], names[1] if len(names) > 1 else names[0]
    duo = [a, b] if a != b else [a]

    def who(*cast: tuple[str, str]) -> list[dict[str, str]]:
        return [{"name": c, "position": pos, "pose": "standing", "look": ""} for c, pos in cast]

    pair = who((a, "left"), (b, "right")) if len(duo) == 2 else who((a, "center"))
    return {
        "caption": f"Page {n}",
        "panels": [
            {
                "setting": "the same place as before",
                "action": f"{a} has an idea: {idea}",
                "camera": "medium shot",
                "characters": pair,
                "bubbles": [{"kind": "speech", "speaker": a, "text": "I know what to do next."}],
                "alt_text": f"{' and '.join(duo)} stand together, thinking.",
            },
            {
                "setting": "the same place as before",
                "action": idea,
                "camera": "wide shot",
                "characters": pair,
                "bubbles": [{"kind": "caption", "speaker": "", "text": "And so it happened."}],
                "alt_text": f"{' and '.join(duo)} in the middle of the action.",
            },
            {
                "setting": "the same place as before",
                "action": f"{b} reacts",
                "camera": "close-up",
                "characters": who((b, "center")),
                "bubbles": [{"kind": "speech", "speaker": b, "text": "What happens now?"}],
                "alt_text": f"A close-up of {b}, surprised.",
            },
        ],
        "summary": f"{' and '.join(duo)} follow the crowd's idea: {idea}.",
        "continuity_notes": f"Page {n} acted out: {idea}",
    }


# Structured answers by schema title, so the pipeline's parsing runs for real at $0.
FAKE_RESPONDERS: dict[str, Callable[[str], dict[str, Any]]] = {
    "borderline_review": _fake_review,
    "cluster_labels": _fake_labels,
    "page_script": _fake_script,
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


_FIGURE = re.compile(r"^- (.+?), (on the left|in the center|on the right): ", re.MULTILINE)
_SPOT = {"on the left": 0.28, "in the center": 0.5, "on the right": 0.72}


def _placeholder_panel(prompt: str, size: str) -> bytes:
    """A placeholder in the comic's style, drawn in code: the panel's characters as stick
    figures where the prompt puts them (Mia and Bolt get their markers), plus a pastel prop
    whose colour comes from the prompt, so different panels look different. Top third empty."""
    from crowdcomic.seed import art  # Pillow; only needed when a fake image is drawn

    w, h = (int(x) for x in size.split("x"))
    d = _digest(prompt)
    figures = _FIGURE.findall(prompt)

    def draw(c: art.Canvas) -> None:
        g = h * 0.88
        art.ground_line(c, g)
        prop_x = w * (0.15 + 0.7 * d[3] / 255)
        tint = (150 + d[0] % 100, 150 + d[1] % 100, 150 + d[2] % 100)
        c.circle((prop_x, g - 60), 50, tint)
        for name, where in figures:
            x, s = w * _SPOT[where], min(w, h) / 1024
            if "bolt" in name.lower():
                art.bolt(c, x, g, s)
            elif "mia" in name.lower():
                art.mia(c, x, g, s, arms=("down", "up", "reach", "point")[d[4] % 4])
            else:
                _stick(c, x, g, s)

    def _stick(c: art.Canvas, x: float, ground: float, s: float) -> None:
        hip, neck = ground - 130 * s, ground - 300 * s
        c.line([(x - 55 * s, ground), (x, hip), (x + 55 * s, ground)])
        c.line([(x, hip), (x, neck)])
        c.line([(x - 70 * s, neck + 135 * s), (x, neck + 25 * s), (x + 70 * s, neck + 135 * s)])
        c.circle((x, neck - 50 * s), 48 * s)

    return art.render(draw, (w, h))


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
        png = _placeholder_panel(prompt, size)
        return ImageResult(data=png, usage=Usage(images=1), mime="image/png")
