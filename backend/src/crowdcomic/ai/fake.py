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
_PAGES = re.compile(r"^Write pages? (\d+)(?: and (\d+))?:", re.MULTILINE)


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


def _fake_page(n: int, names: list[str], idea: str, crowd: bool) -> dict[str, Any]:
    a, b = names[0], names[1] if len(names) > 1 else names[0]
    duo = [a, b] if a != b else [a]
    what = idea if crowd else "the story moves on"

    def panel(k: int, action: str, who: list[str], line: str) -> dict[str, Any]:
        return {
            "shot": "wide shot" if k in (1, 4) else "medium shot",
            "setting": "the same place as before",
            "action": action,
            "characters": who,
            "narration": f"Page {n}, panel {k}." if k in (1, 6) else "",
            "lines": [{"kind": "speech", "speaker": who[0], "text": line}] if who else [],
            "sfx": "BOOM!" if k == 4 else "",
            "alt_text": f"{' and '.join(who) or 'Nobody'}: {action}.",
        }

    return {
        "caption": f"Page {n}",
        "panels": [
            panel(1, f"{a} has an idea", duo, "I know what to do next."),
            panel(2, "a close-up of a clue", [b], "Look at this."),
            panel(3, f"{a} gets ready", [a], "Here goes."),
            panel(4, what, duo, "It is happening!"),
            panel(5, f"{b} reacts", [b], "What happens now?"),
            panel(6, "a surprise at the door", duo, "Wait, who is that?"),
        ],
        "summary": f"{' and '.join(duo)}: {what}.",
    }


def _fake_script(prompt: str) -> dict[str, Any]:
    """Plain but valid lettered pages: page A acts out the crowd's choice with the cast."""
    cast_block = prompt.split("<cast>", 1)[-1].split("</cast>", 1)[0]
    names = _CAST.findall(cast_block) or ["Someone"]
    choice = _CHOICE.search(prompt)
    idea = " ".join((choice.group(1) if choice else "something happens").split()[:12])
    m = _PAGES.search(prompt)
    first = int(m.group(1)) if m else 1
    last = int(m.group(2)) if m and m.group(2) else first
    pages = [
        _fake_page(n, names, idea, crowd=choice is not None and n == first)
        for n in range(first, last + 1)
    ]
    return {
        "pages": pages,
        "new_characters": [],
        "continuity_notes": f"Pages {first}-{last} acted out: {idea}",
        "plan_update": "",
    }


def _fake_bible(prompt: str) -> dict[str, Any]:
    """A small, fixed story for the genesis step (crowdcomic.story)."""
    return {
        "title": "The Fake Lighthouse",
        "slug": "the-fake-lighthouse",
        "premise": "A keeper and her robot look for the light that went out.",
        "genre": "cozy mystery",
        "tone": "warm, curious",
        "setting": "a small island with one lighthouse",
        "world_rules": ["The light never goes out on its own."],
        "art_direction": "Sea blues and lamp yellows.",
        "cast": [
            {
                "name": "Ada",
                "role": "the keeper",
                "personality": "Careful and brave.",
                "want": "to find the light",
                "look": "stick figure with a yellow raincoat",
            },
            {
                "name": "Cog",
                "role": "her robot",
                "personality": "Literal and loyal.",
                "want": "to find the light",
                "look": "small grey box robot with one round eye",
            },
            {
                "name": "Gull",
                "role": "the suspect",
                "personality": "Hungry and shifty.",
                "want": "to find the light",
                "look": "white seagull with an orange beak",
            },
        ],
        "plan": {
            "answer": "The seagulls stole the bulb.",
            "outline": [{"pages": f"{k}-{k + 1}", "beat": f"Beat {k}"} for k in (1, 3, 5, 7, 9)],
            "ending": "The light shines again.",
        },
    }


# Structured answers by schema title, so the pipeline's parsing runs for real at $0.
FAKE_RESPONDERS: dict[str, Callable[[str], dict[str, Any]]] = {
    "borderline_review": _fake_review,
    "cluster_labels": _fake_labels,
    "round_script": _fake_script,
    "story_bible": _fake_bible,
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
    if "6 panels in 3 rows" in prompt:
        return _placeholder_page(d, w, h)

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


def _placeholder_page(d: bytes, w: int, h: int) -> bytes:
    """A lettered page's placeholder: the 6-panel grid, each with a stick figure and a tint."""
    from crowdcomic.seed import art

    m, gap = 24, 20
    row_h = (h - 2 * m - 2 * gap) / 3
    inner = w - 2 * m - gap
    splits = (0.6, 0.4, 0.5)  # left panel's share of each row
    boxes: list[tuple[float, float, float, float]] = []
    for row, share in enumerate(splits):
        y0 = m + row * (row_h + gap)
        x_mid = m + inner * share
        boxes += [(m, y0, x_mid, y0 + row_h), (x_mid + gap, y0, w - m, y0 + row_h)]

    def draw(c: art.Canvas) -> None:
        for k, (x0, y0, x1, y1) in enumerate(boxes):
            tint = (170 + d[k] % 80, 170 + d[k + 6] % 80, 170 + d[k + 12] % 80)
            c.rect((x0, y0, x1, y1), tint)
            x, g, s = (x0 + x1) / 2, y1 - 30, (y1 - y0) / 700
            c.line([(x - 40 * s, g), (x, g - 120 * s), (x + 40 * s, g)])
            c.line([(x, g - 120 * s), (x, g - 280 * s)])
            c.circle((x, g - 330 * s), 45 * s)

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
