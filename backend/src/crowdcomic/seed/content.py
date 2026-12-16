"""Provisional first comic (placeholder until the style guide spike #10 is approved)."""

from dataclasses import dataclass, field
from typing import Any

from crowdcomic.comic import Bubble, Panel, panel_path, reference_sheet_path
from crowdcomic.seed import art

SLUG = "signal-lost"


@dataclass(frozen=True)
class CharacterSeed:
    name: str
    personality: str
    visual_descriptor: str


@dataclass(frozen=True)
class ComicSeed:
    slug: str
    title: str
    premise: str
    style_guide: str
    story_bible: dict[str, Any]
    characters: tuple[CharacterSeed, ...]
    page_caption: str
    page_summary: str
    panels: tuple[Panel, ...]
    reference_sheet_path: str
    images: dict[str, bytes] = field(default_factory=dict, repr=False)


STYLE_GUIDE = (
    "Stick-figure comic. Thick black ink lines, pure white background, flat pastel accent "
    "colors, minimal background props. No text, no letters, no speech bubbles. Keep the top "
    "third of the frame empty."
)

CHARACTERS = (
    CharacterSeed(
        name="Mia",
        personality="Stubborn amateur radio hobbyist; brave, sarcastic, secretly lonely.",
        visual_descriptor="stick figure with a round white head and a long red scarf",
    ),
    CharacterSeed(
        name="Bolt",
        personality="Tiny robot that fell from the sky; literal-minded, repeats what it hears.",
        visual_descriptor=(
            "small pale-grey box robot with two dot eyes and a yellow lightning-bolt antenna"
        ),
    ),
)

PANELS = (
    Panel(
        panel_index=1,
        image_path=panel_path(SLUG, 1, 1),
        width=1024,
        height=1024,
        alt_text="Mia, a stick figure in a red scarf, reaches for a yellow radio on a table. "
        "Blue static waves ripple from its antenna.",
        bubbles=(
            Bubble(kind="caption", text="Night one. The radio was supposed to be broken."),
            Bubble(kind="speech", speaker="Mia", text="Hello? Is someone there?", anchor_x=0.35),
        ),
    ),
    Panel(
        panel_index=2,
        image_path=panel_path(SLUG, 1, 2),
        width=1024,
        height=1024,
        alt_text="A small grey box robot with a yellow lightning-bolt antenna lands in a puff "
        "of dust. Mia throws her arms up in surprise.",
        bubbles=(
            Bubble(
                kind="speech", speaker="Bolt", text="Beep. Hello? Is someone there?", anchor_x=0.68
            ),
            Bubble(kind="thought", speaker="Mia", text="...it just repeated me.", anchor_x=0.29),
        ),
    ),
    Panel(
        panel_index=3,
        image_path=panel_path(SLUG, 1, 3),
        width=1024,
        height=1024,
        alt_text="Mia points at a red-and-white lighthouse on a distant cliff, its yellow light "
        "shining. Bolt stands beside her.",
        bubbles=(
            Bubble(kind="speech", speaker="Bolt", text="Signal source: that way.", anchor_x=0.22),
            Bubble(
                kind="speech",
                speaker="Mia",
                text="The lighthouse? It's been dark for twenty years.",
                anchor_x=0.41,
            ),
        ),
    ),
)


def first_comic() -> ComicSeed:
    images = {p.image_path: art.render(art.PANELS[p.panel_index]) for p in PANELS}
    sheet = reference_sheet_path(SLUG)
    images[sheet] = art.render(art.reference_sheet, art.SHEET_SIZE)
    return ComicSeed(
        slug=SLUG,
        title="Signal Lost",
        premise=(
            "Mia, a stubborn radio hobbyist, and Bolt, a tiny robot that fell out of the sky, "
            "try to find out who keeps broadcasting from the abandoned lighthouse."
        ),
        style_guide=STYLE_GUIDE,
        story_bible={
            "tone": "light mystery, warm humor, all ages",
            "setting": "a windy coastal town at night; an abandoned lighthouse on the cliff",
            "rules": ["no gore", "no real people or brands", "Bolt only repeats or states facts"],
            "provisional": True,
        },
        characters=CHARACTERS,
        page_caption="The broadcast",
        page_summary=(
            "Mia's broken radio picks up a voice. When she answers, a tiny robot, Bolt, falls "
            "from the sky and repeats her words, then points to the long-dark lighthouse as "
            "the signal's source."
        ),
        panels=PANELS,
        reference_sheet_path=sheet,
        images=images,
    )
