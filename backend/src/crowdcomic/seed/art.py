"""Placeholder stick-figure art for the seeded first page, drawn in code: free and deterministic.

Follows the style rules in docs/ARCHITECTURE.md §2.4: thick black ink, white background, flat
pastel accents, no text, and an empty top band where the frontend draws the speech bubbles.
The real art comes from the image model once the style guide (#10) and settings spike (#11) land.
"""

import io
from collections.abc import Callable

from PIL import Image, ImageDraw

SS = 2  # supersampling factor: draw big, downscale with LANCZOS for anti-aliased lines
INK = (17, 17, 17)
WHITE = (255, 255, 255)
RED = (228, 87, 46)  # Mia's scarf
YELLOW = (242, 193, 78)  # Bolt's antenna, lighthouse light
BLUE = (154, 209, 212)  # radio waves
GREY = (190, 190, 190)
STEEL = (214, 222, 230)  # Bolt's body
LINE = 12

Pt = tuple[float, float]


class Canvas:
    def __init__(self, width: int, height: int):
        self.width, self.height = width, height
        self.img = Image.new("RGB", (width * SS, height * SS), WHITE)
        self.d = ImageDraw.Draw(self.img)

    def _p(self, pts: list[Pt]) -> list[tuple[float, float]]:
        return [(x * SS, y * SS) for x, y in pts]

    def line(self, pts: list[Pt], color: tuple[int, int, int] = INK, w: int = LINE) -> None:
        self.d.line(self._p(pts), fill=color, width=w * SS, joint="curve")
        for x, y in pts[:: len(pts) - 1]:  # round caps
            r = w * SS / 2
            self.d.ellipse((x * SS - r, y * SS - r, x * SS + r, y * SS + r), fill=color)

    def circle(
        self, c: Pt, r: float, fill: tuple[int, int, int] | None = WHITE, w: int = LINE
    ) -> None:
        x, y = c
        self.d.ellipse(
            ((x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS),
            fill=fill,
            outline=INK if w else None,
            width=w * SS,
        )

    def rect(
        self, box: tuple[float, float, float, float], fill: tuple[int, int, int] = WHITE
    ) -> None:
        x0, y0, x1, y1 = box
        self.d.rounded_rectangle(
            (x0 * SS, y0 * SS, x1 * SS, y1 * SS),
            radius=10 * SS,
            fill=fill,
            outline=INK,
            width=LINE * SS,
        )

    def poly(self, pts: list[Pt], fill: tuple[int, int, int], w: int = LINE // 2) -> None:
        self.d.polygon(self._p(pts), fill=fill, outline=INK if w else None, width=w * SS)

    def arc(self, c: Pt, r: float, start: float, end: float, color: tuple[int, int, int]) -> None:
        x, y = c
        self.d.arc(
            ((x - r) * SS, (y - r) * SS, (x + r) * SS, (y + r) * SS),
            start,
            end,
            fill=color,
            width=LINE * SS,
        )

    def png(self) -> bytes:
        out = self.img.resize((self.width, self.height), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        out.save(buf, format="PNG", optimize=True)
        return buf.getvalue()


def mia(c: Canvas, x: float, ground: float, s: float = 1.0, arms: str = "down") -> None:
    """Stick figure with a red scarf (her identifier)."""
    hip = ground - 130 * s
    neck = hip - 170 * s
    head = (x, neck - 50 * s)
    c.line([(x - 55 * s, ground), (x, hip), (x + 55 * s, ground)])
    c.line([(x, hip), (x, neck)])
    shoulder = neck + 25 * s
    if arms == "up":
        c.line([(x - 80 * s, shoulder - 110 * s), (x, shoulder), (x + 80 * s, shoulder - 110 * s)])
    elif arms == "reach":
        c.line([(x - 70 * s, shoulder + 100 * s), (x, shoulder)])
        c.line([(x, shoulder), (x + 120 * s, shoulder + 40 * s)])
    elif arms == "point":
        c.line([(x - 70 * s, shoulder + 100 * s), (x, shoulder)])
        c.line([(x, shoulder), (x + 140 * s, shoulder - 70 * s)])
    else:
        c.line([(x - 70 * s, shoulder + 110 * s), (x, shoulder), (x + 70 * s, shoulder + 110 * s)])
    c.circle(head, 48 * s)
    # Scarf: a band at the neck and a tail flying left.
    c.poly(
        [
            (x - 30 * s, neck),
            (x - 130 * s, neck + 30 * s),
            (x - 115 * s, neck + 80 * s),
            (x - 15 * s, neck + 26 * s),
        ],
        RED,
    )
    c.poly(
        [
            (x - 46 * s, neck - 14 * s),
            (x + 46 * s, neck - 14 * s),
            (x + 40 * s, neck + 22 * s),
            (x - 40 * s, neck + 22 * s),
        ],
        RED,
    )


def bolt(c: Canvas, x: float, ground: float, s: float = 1.0) -> None:
    """Small box robot with a yellow lightning-bolt antenna (its identifier)."""
    c.line([(x - 30 * s, ground), (x - 25 * s, ground - 60 * s)])
    c.line([(x + 30 * s, ground), (x + 25 * s, ground - 60 * s)])
    c.rect((x - 65 * s, ground - 160 * s, x + 65 * s, ground - 55 * s), STEEL)
    c.rect((x - 50 * s, ground - 250 * s, x + 50 * s, ground - 170 * s), STEEL)
    c.circle((x - 20 * s, ground - 212 * s), 9 * s, INK, 0)
    c.circle((x + 20 * s, ground - 212 * s), 9 * s, INK, 0)
    top = ground - 250 * s
    c.line([(x, top), (x, top - 30 * s)], w=8)
    c.poly(
        [
            (x - 8 * s, top - 25 * s),
            (x + 40 * s, top - 85 * s),
            (x + 8 * s, top - 80 * s),
            (x + 30 * s, top - 140 * s),
            (x - 40 * s, top - 60 * s),
            (x - 6 * s, top - 65 * s),
        ],
        YELLOW,
    )


def ground_line(c: Canvas, y: float) -> None:
    c.line([(40, y), (c.width - 40, y)], GREY, 8)


def panel_1(c: Canvas) -> None:
    g = 900
    ground_line(c, g)
    mia(c, 360, g, arms="reach")
    c.line([(560, 740), (560, g)])  # table legs + top
    c.line([(800, 740), (800, g)])
    c.line([(530, 740), (830, 740)])
    c.rect((590, 620, 770, 740), YELLOW)  # radio
    c.circle((640, 680), 26)
    c.line([(740, 620), (790, 520)])
    for r in (60, 100, 140):  # crackle
        c.arc((790, 520), r, 280, 350, BLUE)


def panel_2(c: Canvas) -> None:
    g = 900
    ground_line(c, g)
    mia(c, 300, g, arms="up")
    bolt(c, 700, g)
    for dx in (-120, -80, 80, 120):  # dust puffs
        c.arc((700 + dx, g - 4), 26, 180, 360, GREY)
    for dx in (-60, 0, 60):  # fall lines
        c.line([(700 + dx, 420), (700 + dx, 500)], GREY, 8)


def panel_3(c: Canvas) -> None:
    g = 900
    c.line([(40, g), (520, g), (700, 760), (980, 760)], GREY, 8)  # path up to the cliff
    bolt(c, 230, g, s=0.85)
    mia(c, 420, g, s=0.85, arms="point")
    lx = 840  # lighthouse on the cliff
    c.poly([(lx - 55, 760), (lx + 55, 760), (lx + 35, 520), (lx - 35, 520)], WHITE)
    c.poly([(lx - 47, 680), (lx + 47, 680), (lx + 42, 630), (lx - 42, 630)], RED)
    c.rect((lx - 40, 460, lx + 40, 520), YELLOW)
    c.poly([(lx - 40, 470), (lx - 220, 420), (lx - 220, 540), (lx - 40, 510)], YELLOW, 0)
    c.poly([(lx - 50, 460), (lx + 50, 460), (lx, 420)], INK, 0)


def reference_sheet(c: Canvas) -> None:
    g = 900
    ground_line(c, g)
    mia(c, 480, g, s=1.25)
    bolt(c, 1080, g, s=1.4)


PANEL_SIZE = (1024, 1024)
SHEET_SIZE = (1536, 1024)
PANELS: dict[int, Callable[[Canvas], None]] = {1: panel_1, 2: panel_2, 3: panel_3}


def render(draw: Callable[[Canvas], None], size: tuple[int, int] = PANEL_SIZE) -> bytes:
    c = Canvas(*size)
    draw(c)
    return c.png()
