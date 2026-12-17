"""A new comic, written by Claude (#12): premise, cast, and the hidden story plan.

One Sonnet call (structured output) turns a short brief (genre, mood) into the story bible:
title, public premise, setting and rules, 3-5 characters with fixed looks, and the plan that
readers never see: the answer to the mystery, a beat per round of pages, and the ending. The
house art style is fixed in code; the model only adds a line of art direction.

The cast's reference sheet is one more image call (`reference_sheet` task), drawn once and sent
with every page so the characters stay the same."""

import re
import uuid
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from crowdcomic.ai.service import AI
from crowdcomic.moderation.policy import judge

TASK = "story_bible"
SHEET_TASK = "reference_sheet"
SCHEMA_TITLE = "story_bible"
MAX_PAGES = 10
PAGES_PER_ROUND = 2

HOUSE_STYLE = (
    "Stick-figure comic. Thick black ink lines, flat pastel accent colors, simple but complete "
    "backgrounds in every panel (keep places and lighting consistent across panels). "
    "Expressive poses and faces made of a few strokes."
)


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, str_strip_whitespace=True)


class CastEntry(_Model):
    name: str = Field(min_length=1, max_length=40)
    role: str = Field(min_length=1, max_length=120)
    personality: str = Field(min_length=1, max_length=300)
    want: str = Field(min_length=1, max_length=200)
    look: str = Field(min_length=1, max_length=300)  # visual only: it goes into image prompts

    def character_notes(self) -> str:
        """characters.personality: who they are and what they want (prompts, not images)."""
        return f"{self.personality} Wants: {self.want}"


class Beat(_Model):
    pages: str = Field(min_length=1, max_length=10)
    beat: str = Field(min_length=1, max_length=600)


class Plan(_Model):
    answer: str = Field(min_length=1, max_length=800)
    outline: list[Beat] = Field(min_length=MAX_PAGES // PAGES_PER_ROUND)
    ending: str = Field(min_length=1, max_length=600)


class Bible(_Model):
    title: str = Field(min_length=1, max_length=60)
    slug: str = Field(min_length=1, max_length=60)
    premise: str = Field(min_length=1, max_length=500)
    genre: str = Field(min_length=1, max_length=80)
    tone: str = Field(min_length=1, max_length=200)
    setting: str = Field(min_length=1, max_length=600)
    world_rules: list[str] = Field(max_length=8)
    art_direction: str = Field(default="", max_length=400)
    cast: list[CastEntry] = Field(min_length=3, max_length=5)
    plan: Plan

    @field_validator("slug")
    @classmethod
    def _slug(cls, v: str) -> str:
        v = re.sub(r"[^a-z0-9]+", "-", v.lower()).strip("-")
        if not v:
            raise ValueError("empty slug")
        return v

    def story_bible(self) -> dict[str, Any]:
        """What goes in comics.story_bible (backend-only)."""
        return {
            "genre": self.genre,
            "tone": self.tone,
            "setting": self.setting,
            "world_rules": self.world_rules,
            "roles": {c.name: c.role for c in self.cast},
        }

    def story_plan(self) -> dict[str, Any]:
        """What goes in comics.story_plan (hidden from readers)."""
        return self.plan.model_dump() | {"revisions": []}

    def style_guide(self) -> str:
        return f"{HOUSE_STYLE} {self.art_direction}".strip()

    def texts(self) -> list[str]:
        out = [self.title, self.premise, self.setting, *self.world_rules, self.art_direction]
        out += [f"{c.name}: {c.character_notes()} {c.look}" for c in self.cast]
        out += [self.plan.answer, self.plan.ending, *(b.beat for b in self.plan.outline)]
        return out


SYSTEM = f"""You create a new web comic for all ages, told in {MAX_PAGES} pages and drawn as \
expressive stick figures. Readers steer it: every round they suggest what happens next, the \
most suggested idea happens on the next page, and then the story makes its own move on the \
page after. So the story needs a strong, simple spine that can absorb surprises.

Write:
- `title` (at most 5 words) and a URL `slug` from it.
- `premise`: the public hook shown above every page, at most 45 words, no spoilers.
- `genre`, `tone`, `setting` (places the story will visit), and up to 6 `world_rules`.
- `art_direction`: one sentence of palette and mood for the artist (the stick-figure style is \
fixed).
- `cast`: 3 to 5 characters. Short, distinct names. Each `look` must make them instantly \
recognisable as stick figures: head shape, one or two signature items, and exact colours \
(at most 30 words). `look` is only what can be drawn: no wants or traits there. Give every \
character a clear `want`.
- `plan` (hidden from readers): `answer` = the truth behind the mystery, with the clues that \
point to it; `outline` = exactly {MAX_PAGES // PAGES_PER_ROUND} beats, one per pair of pages \
(`pages` "1-2", "3-4", ...), where pages 1-2 are the opening, every later pair escalates, and \
pages 9-10 reveal the answer and end the story; `ending` = how it resolves, warmly.
- No real people, no brands, no gore, no romance."""


def _string(**extra: Any) -> dict[str, Any]:
    return {"type": "string", **extra}


SCHEMA: dict[str, Any] = {
    "title": SCHEMA_TITLE,
    "type": "object",
    "properties": {
        "title": _string(),
        "slug": _string(),
        "premise": _string(),
        "genre": _string(),
        "tone": _string(),
        "setting": _string(),
        "world_rules": {"type": "array", "items": _string()},
        "art_direction": _string(),
        "cast": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": _string(),
                    "role": _string(),
                    "personality": _string(),
                    "want": _string(),
                    "look": _string(),
                },
                "required": ["name", "role", "personality", "want", "look"],
                "additionalProperties": False,
            },
        },
        "plan": {
            "type": "object",
            "properties": {
                "answer": _string(),
                "outline": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {"pages": _string(), "beat": _string()},
                        "required": ["pages", "beat"],
                        "additionalProperties": False,
                    },
                },
                "ending": _string(),
            },
            "required": ["answer", "outline", "ending"],
            "additionalProperties": False,
        },
    },
    "required": [
        "title",
        "slug",
        "premise",
        "genre",
        "tone",
        "setting",
        "world_rules",
        "art_direction",
        "cast",
        "plan",
    ],
    "additionalProperties": False,
}


class BibleRejected(Exception):
    pass


def parse_bible(data: dict[str, Any]) -> Bible:
    try:
        bible = Bible.model_validate(data)
    except ValidationError as exc:
        first = exc.errors()[0]
        where = ".".join(str(x) for x in first["loc"])
        raise BibleRejected(f"invalid bible: {where}: {first['msg']}") from exc
    names = [c.name.casefold() for c in bible.cast]
    if len(set(names)) != len(names):
        raise BibleRejected("two characters share a name")
    return bible


async def write_bible(ai: AI, brief: str, *, comic_id: uuid.UUID | None = None) -> Bible:
    data = await ai.complete_json(
        TASK,
        system=SYSTEM,
        prompt=f"<brief>\n{' '.join(brief.split())}\n</brief>\n\nCreate the comic.",
        schema=SCHEMA,
        comic_id=comic_id,
    )
    bible = parse_bible(data)
    [result] = await ai.moderate("moderation", ["\n".join(bible.texts())])
    if judge(result).status == "rejected":
        raise BibleRejected("the story failed moderation")
    return bible


def sheet_prompt(style_guide: str, cast: list[tuple[str, str]]) -> str:
    """The cast line-up: everyone side by side, full body, name lettered underneath."""
    lines = [
        style_guide.strip(),
        "",
        "A character reference sheet on a plain white background: the characters stand side by "
        "side in one row, full body, facing the viewer, evenly spaced, with each name lettered "
        "in clean capitals under them. No other text.",
        "",
        "Characters, left to right (draw each exactly as described):",
    ]
    lines += [f"- {name}: {' '.join(look.split())}" for name, look in cast]
    return "\n".join(lines)
