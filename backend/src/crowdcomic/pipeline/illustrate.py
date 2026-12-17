"""Panel art (V10, #78): one image call per panel. docs/ARCHITECTURE.md §2.4.

Every prompt starts with the comic's style guide and repeats each cast member's visual
descriptor word for word, so the same character looks the same on every page; the cast's
reference sheet goes along as a reference image. The image model never draws text: the top of
the frame stays empty and the reader draws the bubbles there.

Images land at a deterministic path per comic, page and panel, so a retry overwrites instead of
piling up files."""

import io

from PIL import Image

from crowdcomic.comic import panel_path
from crowdcomic.pipeline.script import ScriptContext, ScriptPanel

TASK = "panel_image"

_EXT = {"image/png": "png", "image/webp": "webp", "image/jpeg": "jpg"}

_POSITION = {"left": "on the left", "center": "in the center", "right": "on the right"}


def panel_prompt(ctx: ScriptContext, panel: ScriptPanel, index: int, total: int) -> str:
    cast = {c.name.casefold(): c for c in ctx.cast}
    lines = [
        ctx.style_guide.strip(),
        "",
        f"Comic panel {index} of {total}. Camera: {panel.camera}.",
        f"Setting: {panel.setting}",
    ]
    if panel.characters:
        lines.append("Characters (draw each exactly as described):")
        for ch in panel.characters:
            member = cast.get(ch.name.casefold())
            look = member.visual_descriptor if member else (ch.look or "a plain stick figure")
            lines.append(f"- {ch.name}, {_POSITION[ch.position]}: {look}. Pose: {ch.pose}")
    else:
        lines.append("No characters in this panel.")
    lines += [
        f"Action: {panel.action}",
        "",
        "Keep the top third of the image empty (plain background only): speech bubbles are "
        "added there later. No text, letters, numbers, signs or speech bubbles anywhere.",
    ]
    return "\n".join(lines)


def reference_paths(ctx: ScriptContext, panel: ScriptPanel) -> list[str]:
    """Reference images for the cast members in this panel (one shared sheet today), deduped."""
    in_panel = {c.name.casefold() for c in panel.characters}
    paths: list[str] = []
    for member in ctx.cast:
        p = member.reference_image_path
        if p and member.name.casefold() in in_panel and p not in paths:
            paths.append(p)
    return paths


def image_size(data: bytes) -> tuple[int, int]:
    """Width and height read from the image itself (the provider may round the size)."""
    with Image.open(io.BytesIO(data)) as img:
        return img.size


def art_path(ctx: ScriptContext, index: int, mime: str) -> str:
    ext = _EXT.get(mime)
    if ext is None:
        raise ValueError(f"unsupported image type {mime!r}")
    return panel_path(ctx.slug, ctx.page_number, index, ext)
