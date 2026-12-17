"""Page art: one gpt-image-2 call per page, lettered by the model (#11). ARCHITECTURE.md §2.4.

The prompt follows the #11 test that worked (C:/Dev/crowd-comic-spikes/page-image): the comic's
style guide, the fixed 6-panel layout, every character on the page with their descriptor word
for word, then each panel with its narration box, bubbles and sound effects, spelled exactly.
The cast's reference sheet goes along as a reference image.

Images land at a deterministic path per comic and page, so a retry overwrites instead of piling
up files."""

import io

from PIL import Image

from crowdcomic.comic import page_image_path
from crowdcomic.pipeline.script import PageScript, RoundScript, ScriptContext

TASK = "page_image"

_EXT = {"image/png": "png", "image/webp": "webp", "image/jpeg": "jpg"}

LAYOUT = """Page layout: a portrait comic page with 6 panels in 3 rows, separated by clean white \
gutters, each panel framed by a thick black border:
- Row 1: panel 1 (left, wide, about 60%) and panel 2 (right, narrow).
- Row 2: panel 3 (left, narrow) and panel 4 (right, wide, the biggest moment).
- Row 3: panel 5 (left) and panel 6 (right), equal width."""

LETTERING = """Letter every narration box, bubble and sound effect in clean, clear comic \
lettering, spelled exactly as given, with bubble tails pointing to the speaker. Narration boxes \
sit in a top corner of their panel. No page numbers, titles or other text."""


def _looks(ctx: ScriptContext, script: RoundScript) -> dict[str, tuple[str, str]]:
    """casefolded name → (name, look), for the cast and this round's new characters."""
    out = {c.name.casefold(): (c.name, c.visual_descriptor) for c in ctx.cast}
    out.update({c.name.casefold(): (c.name, c.look) for c in script.new_characters})
    return out


def page_prompt(ctx: ScriptContext, script: RoundScript, page: PageScript) -> str:
    looks = _looks(ctx, script)
    on_page: list[str] = []
    for p in page.panels:
        for name in p.characters:
            if name.casefold() not in on_page:
                on_page.append(name.casefold())
    lines = [ctx.style_guide.strip(), "", LAYOUT, ""]
    if on_page:
        has_sheet = any(reference_paths(ctx, page))
        sheet = "; see the reference sheet" if has_sheet else ""
        lines.append(f"Characters (draw them exactly the same in every panel{sheet}):")
        for key in on_page:
            name, look = looks.get(key, (key, "a plain stick figure"))
            lines.append(f"- {name}: {' '.join(look.split())}")
        lines.append("")
    for k, p in enumerate(page.panels, start=1):
        who = ", ".join(looks.get(n.casefold(), (n, ""))[0] for n in p.characters)
        lines.append(f"Panel {k}: {p.shot}. {p.setting}. {p.action}")
        if who:
            lines.append(f"  In the panel: {who}.")
        if p.narration:
            lines.append(f'  Narration box: "{p.narration}"')
        for ln in p.lines:
            kind = "Speech bubble" if ln.kind == "speech" else "Thought bubble"
            speaker = looks.get(ln.speaker.casefold(), (ln.speaker, ""))[0]
            lines.append(f'  {kind} from {speaker}: "{ln.text}"')
        if p.sfx:
            lines.append(f'  Big sound effect lettering: "{p.sfx}"')
    lines += ["", LETTERING]
    return "\n".join(lines)


def reference_paths(ctx: ScriptContext, page: PageScript) -> list[str]:
    """Reference images of the cast members on this page (one shared sheet today), deduped."""
    on_page = {n.casefold() for p in page.panels for n in p.characters}
    paths: list[str] = []
    for member in ctx.cast:
        p = member.reference_image_path
        if p and member.name.casefold() in on_page and p not in paths:
            paths.append(p)
    return paths


def image_size(data: bytes) -> tuple[int, int]:
    """Width and height read from the image itself (the provider may round the size)."""
    with Image.open(io.BytesIO(data)) as img:
        return img.size


def art_path(ctx: ScriptContext, page_number: int, mime: str) -> str:
    ext = _EXT.get(mime)
    if ext is None:
        raise ValueError(f"unsupported image type {mime!r}")
    return page_image_path(ctx.slug, page_number, ext)
