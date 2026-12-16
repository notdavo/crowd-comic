"""Idempotent seed: the first comic, its characters, reference sheet and published page 1.

Usage (from backend/, with DATABASE_URL, SUPABASE_URL and SUPABASE_SECRET_KEY in .env):

    uv run python -m crowdcomic.seed            # upload images + upsert rows
    uv run python -m crowdcomic.seed --dry-run  # render images and validate, touch nothing

Re-running is safe: images overwrite the same deterministic paths and rows are upserted by
their natural keys (comic slug, character name, page number, panel index). An existing comic's
status is never changed, so re-seeding can't reactivate or pause a running comic.
"""

import argparse
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb

from crowdcomic.rounds import next_close_at
from crowdcomic.seed.content import ComicSeed, first_comic
from crowdcomic.settings import get_settings
from crowdcomic.storage import ObjectStore, SupabaseStorage


@dataclass(frozen=True)
class SeedResult:
    comic_id: UUID
    page_id: UUID
    panel_ids: tuple[UUID, ...]
    round_id: UUID | None


def upload_images(store: ObjectStore, seed: ComicSeed) -> None:
    for path, data in sorted(seed.images.items()):
        store.upload(path, data, "image/png")


def upsert(conn: psycopg.Connection, seed: ComicSeed) -> SeedResult:
    """Write all rows in the caller's transaction."""
    comic_id = _one(
        conn.execute(
            """
            insert into public.comics (slug, title, premise, story_bible, style_guide, status)
            values (%s, %s, %s, %s, %s, 'active')
            on conflict (slug) do update set
              title = excluded.title, premise = excluded.premise,
              story_bible = excluded.story_bible, style_guide = excluded.style_guide
            returning id
            """,
            (seed.slug, seed.title, seed.premise, Jsonb(seed.story_bible), seed.style_guide),
        ).fetchone()
    )
    for ch in seed.characters:
        conn.execute(
            """
            insert into public.characters
              (comic_id, name, personality, visual_descriptor, reference_image_path)
            values (%s, %s, %s, %s, %s)
            on conflict (comic_id, name) do update set
              personality = excluded.personality,
              visual_descriptor = excluded.visual_descriptor,
              reference_image_path = excluded.reference_image_path
            """,
            (comic_id, ch.name, ch.personality, ch.visual_descriptor, seed.reference_sheet_path),
        )
    page_id = _one(
        conn.execute(
            """
            insert into public.pages
              (comic_id, page_number, caption, summary, is_published, published_at)
            values (%s, 1, %s, %s, true, now())
            on conflict (comic_id, page_number) do update set
              caption = excluded.caption, summary = excluded.summary
            returning id
            """,
            (comic_id, seed.page_caption, seed.page_summary),
        ).fetchone()
    )
    panel_ids = []
    for p in seed.panels:
        bubbles = [b.model_dump(exclude_none=True) for b in p.bubbles]
        panel_ids.append(
            _one(
                conn.execute(
                    """
                    insert into public.panels
                      (page_id, panel_index, image_path, width, height, bubbles, alt_text)
                    values (%s, %s, %s, %s, %s, %s, %s)
                    on conflict (page_id, panel_index) do update set
                      image_path = excluded.image_path, width = excluded.width,
                      height = excluded.height, bubbles = excluded.bubbles,
                      alt_text = excluded.alt_text
                    returning id
                    """,
                    (
                        page_id,
                        p.panel_index,
                        p.image_path,
                        p.width,
                        p.height,
                        Jsonb(bubbles),
                        p.alt_text,
                    ),
                ).fetchone()
            )
        )
    round_id = open_next_round(conn, comic_id, datetime.now(UTC))
    return SeedResult(comic_id, page_id, tuple(panel_ids), round_id)


def open_next_round(conn: psycopg.Connection, comic_id: UUID, now: datetime) -> UUID | None:
    """Open the round for the page after the latest published one, closing per D12.

    Idempotent: returns the comic's open round if it has one. Opens nothing (returns None) when
    the comic isn't active or its last page is already out. The tick (V9) takes this over.
    """
    row = conn.execute(
        "select id from public.rounds where comic_id = %s and status = 'open'", (comic_id,)
    ).fetchone()
    if row:
        return _one(row)
    row = conn.execute(
        """
        insert into public.rounds (comic_id, target_page_number, opens_at, closes_at)
        select c.id, coalesce(max(p.page_number), 0) + 1, %(now)s, %(closes)s
        from public.comics c
        left join public.pages p on p.comic_id = c.id and p.is_published
        where c.id = %(comic)s and c.status = 'active'
        group by c.id, c.max_pages
        having coalesce(max(p.page_number), 0) < c.max_pages
        on conflict (comic_id, target_page_number) do nothing
        returning id
        """,
        {"comic": comic_id, "now": now, "closes": next_close_at(now)},
    ).fetchone()
    return _one(row) if row else None


def _one(row: tuple[UUID] | None) -> UUID:
    assert row is not None
    return row[0]


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    args.add_argument("--dry-run", action="store_true", help="render and validate only")
    dry = args.parse_args(argv).dry_run

    seed = first_comic()
    print(f"seed '{seed.slug}': {len(seed.panels)} panels, {len(seed.images)} images")
    if dry:
        return 0

    s = get_settings()
    if not (s.database_url and s.supabase_url and s.supabase_secret_key):
        print("DATABASE_URL, SUPABASE_URL and SUPABASE_SECRET_KEY are required", file=sys.stderr)
        return 2
    store = SupabaseStorage(s.supabase_url, s.supabase_secret_key.get_secret_value())
    upload_images(store, seed)  # before the rows, so a published panel never points at nothing
    with psycopg.connect(s.database_url.get_secret_value()) as conn, conn.transaction():
        res = upsert(conn, seed)
    print(f"ok: comic {res.comic_id}, page {res.page_id}, {len(res.panel_ids)} panels")
    print(f"round: {res.round_id or 'none (comic not active, or no pages left)'}")
    print(f"sheet: {store.public_url(seed.reference_sheet_path)}")
    return 0
