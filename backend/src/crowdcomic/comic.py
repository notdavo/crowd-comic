"""Comic domain models shared by the seed script and (later) the narrative/publishing pipeline.

`panels.bubbles` is stored as JSON in this shape; the frontend renders it as SVG speech bubbles
on top of the panel image (the image model never draws text).
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

BubbleKind = Literal["speech", "thought", "caption"]


class Bubble(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    kind: BubbleKind
    text: str = Field(min_length=1, max_length=200)
    # Who says it. Captions have no speaker.
    speaker: str | None = Field(default=None, max_length=40)
    # Horizontal position of the speaker in the panel, 0 = left edge, 1 = right edge.
    # The bubble's tail points there. Ignored for captions.
    anchor_x: float = Field(default=0.5, ge=0, le=1)


class Panel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    panel_index: int = Field(ge=1, le=6)
    image_path: str = Field(pattern=r"^[a-z0-9][a-z0-9/_.-]*$")
    width: int = Field(gt=0)
    height: int = Field(gt=0)
    alt_text: str = Field(min_length=1)
    bubbles: tuple[Bubble, ...] = ()


def comic_prefix(slug: str) -> str:
    """Deterministic Storage prefix for everything that belongs to one comic."""
    return f"comics/{slug}"


def panel_path(slug: str, page_number: int, panel_index: int, ext: str = "png") -> str:
    return f"{comic_prefix(slug)}/pages/{page_number:03d}/panel-{panel_index}.{ext}"


def page_image_path(slug: str, page_number: int, ext: str = "webp") -> str:
    """A lettered page: the whole page is one image."""
    return f"{comic_prefix(slug)}/pages/{page_number:03d}/page.{ext}"


def reference_sheet_path(slug: str, ext: str = "png") -> str:
    return f"{comic_prefix(slug)}/reference-sheet.{ext}"
