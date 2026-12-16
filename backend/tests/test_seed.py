"""Unit tests for the seed content, placeholder art and Storage client (no network, no DB)."""

import io

import httpx
import pytest
from PIL import Image
from pydantic import ValidationError

from crowdcomic.comic import Bubble, Panel, panel_path, reference_sheet_path
from crowdcomic.seed.content import SLUG, first_comic
from crowdcomic.seed.run import main, upload_images
from crowdcomic.storage import SupabaseStorage


def test_paths_are_deterministic() -> None:
    assert panel_path("signal-lost", 1, 2) == "comics/signal-lost/pages/001/panel-2.png"
    assert reference_sheet_path("signal-lost") == "comics/signal-lost/reference-sheet.png"


def test_first_comic_has_three_valid_panels_with_images() -> None:
    seed = first_comic()
    assert seed.slug == SLUG
    assert [p.panel_index for p in seed.panels] == [1, 2, 3]
    assert set(seed.images) == {p.image_path for p in seed.panels} | {seed.reference_sheet_path}
    for p in seed.panels:
        img = Image.open(io.BytesIO(seed.images[p.image_path]))
        assert img.format == "PNG"
        assert img.size == (p.width, p.height)
        assert p.alt_text and p.bubbles
        for b in p.bubbles:
            assert (b.speaker is None) == (b.kind == "caption")
    names = {c.name for c in seed.characters}
    speakers = {b.speaker for p in seed.panels for b in p.bubbles if b.speaker}
    assert speakers <= names


def test_rendering_is_deterministic() -> None:
    assert first_comic().images == first_comic().images


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "shout", "text": "hi"},
        {"kind": "speech", "text": ""},
        {"kind": "speech", "text": "x" * 201},
        {"kind": "speech", "text": "hi", "anchor_x": 1.5},
        {"kind": "speech", "text": "hi", "extra": 1},
    ],
)
def test_bubble_rejects_invalid(bad: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        Bubble.model_validate(bad)


def test_panel_rejects_unsafe_path() -> None:
    with pytest.raises(ValidationError):
        Panel(panel_index=1, image_path="../x.png", width=1, height=1, alt_text="a")


class FakeStore:
    def __init__(self) -> None:
        self.uploads: dict[str, tuple[bytes, str]] = {}

    def upload(self, path: str, data: bytes, content_type: str) -> None:
        self.uploads[path] = (data, content_type)


def test_upload_images_sends_every_image_as_png() -> None:
    seed, store = first_comic(), FakeStore()
    upload_images(store, seed)
    assert set(store.uploads) == set(seed.images)
    assert {ct for _, ct in store.uploads.values()} == {"image/png"}


def test_storage_upload_upserts_with_service_key() -> None:
    seen: list[httpx.Request] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req)
        return httpx.Response(200, json={"Key": "ok"})

    store = SupabaseStorage(
        "https://x.supabase.co/",
        "sb_secret_test",
        httpx.Client(transport=httpx.MockTransport(handler)),
    )
    store.upload("comics/a/p.png", b"\x89PNG", "image/png")
    (req,) = seen
    assert str(req.url) == "https://x.supabase.co/storage/v1/object/comic-assets/comics/a/p.png"
    assert req.headers["apikey"] == "sb_secret_test"
    assert req.headers["x-upsert"] == "true"
    assert req.headers["content-type"] == "image/png"
    assert store.public_url("comics/a/p.png").endswith("/object/public/comic-assets/comics/a/p.png")


def test_storage_upload_raises_on_error() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda _: httpx.Response(403, text="no")))
    with pytest.raises(RuntimeError, match="HTTP 403"):
        SupabaseStorage("https://x.supabase.co", "k", client).upload("a.png", b"", "image/png")


def test_dry_run_touches_nothing(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--dry-run"]) == 0
    assert "3 panels, 4 images" in capsys.readouterr().out
