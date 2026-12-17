"""SQL for starting and ending comics (#12)."""

import uuid
from datetime import datetime
from typing import Any

from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from crowdcomic.story.genesis import MAX_PAGES, PAGES_PER_ROUND, Bible


async def create_draft(pool: AsyncConnectionPool, bible: Bible) -> uuid.UUID:
    """The comic as a draft (hidden from readers) with its cast. A slug already taken gets a
    numeric suffix, so a second story never overwrites the first."""
    async with pool.connection() as conn, conn.transaction():
        slug, n = bible.slug, 1
        while True:
            cur = await conn.execute("select 1 from public.comics where slug = %s", (slug,))
            if await cur.fetchone() is None:
                break
            n += 1
            slug = f"{bible.slug}-{n}"
        cur = await conn.execute(
            """insert into public.comics
                 (slug, title, premise, story_bible, story_plan, style_guide, status, max_pages)
               values (%s, %s, %s, %s, %s, %s, 'draft', %s) returning id""",
            (
                slug,
                bible.title,
                bible.premise,
                Jsonb(bible.story_bible()),
                Jsonb(bible.story_plan()),
                bible.style_guide(),
                MAX_PAGES,
            ),
        )
        row = await cur.fetchone()
        assert row is not None
        comic_id: uuid.UUID = row[0]
        for c in bible.cast:
            await conn.execute(
                """insert into public.characters (comic_id, name, personality, visual_descriptor)
                   values (%s, %s, %s, %s)""",
                (comic_id, c.name, c.character_notes(), c.look),
            )
        return comic_id


async def comic(pool: AsyncConnectionPool, slug: str) -> dict[str, Any]:
    async with pool.connection() as conn:
        cur = conn.cursor(row_factory=dict_row)
        await cur.execute(
            """select id, slug, title, premise, status::text as status, max_pages, story_bible,
                      story_plan, style_guide
                 from public.comics where slug = %s""",
            (slug,),
        )
        row = await cur.fetchone()
        if row is None:
            raise LookupError(f"comic {slug!r} not found")
        await cur.execute(
            """select name, personality, visual_descriptor, reference_image_path
                 from public.characters where comic_id = %s order by name""",
            (row["id"],),
        )
        row["cast"] = await cur.fetchall()
        await cur.execute(
            """select id, target_page_number, page_count, status::text as status, closes_at
                 from public.rounds where comic_id = %s order by target_page_number""",
            (row["id"],),
        )
        row["rounds"] = await cur.fetchall()
        return row


async def set_reference_sheet(pool: AsyncConnectionPool, comic_id: uuid.UUID, path: str) -> None:
    async with pool.connection() as conn:
        await conn.execute(
            "update public.characters set reference_image_path = %s where comic_id = %s",
            (path, comic_id),
        )


async def open_opening(pool: AsyncConnectionPool, comic_id: uuid.UUID, now: datetime) -> uuid.UUID:
    """The opening round: pages 1-2 with no ideas, straight to `scripting`. Idempotent."""
    async with pool.connection() as conn, conn.transaction():
        cur = await conn.execute(
            """insert into public.rounds
                 (comic_id, target_page_number, page_count, opens_at, closes_at, status)
               values (%s, 1, %s, %s - interval '1 minute', %s, 'scripting')
               on conflict (comic_id, target_page_number) do nothing
               returning id""",
            (comic_id, PAGES_PER_ROUND, now, now),
        )
        row = await cur.fetchone()
        if row is None:
            cur = await conn.execute(
                "select id from public.rounds where comic_id = %s and target_page_number = 1",
                (comic_id,),
            )
            row = await cur.fetchone()
        assert row is not None
        round_id: uuid.UUID = row[0]
        return round_id


async def end_comic(pool: AsyncConnectionPool, comic_id: uuid.UUID) -> int:
    """Mark a comic finished (its pages stay readable) and cancel its open round, if any.
    Returns how many rounds were cancelled."""
    async with pool.connection() as conn, conn.transaction():
        await conn.execute(
            "update public.comics set status = 'completed' where id = %s", (comic_id,)
        )
        cur = await conn.execute(
            """update public.rounds set status = 'cancelled', locked_until = null, lease_id = null
                where comic_id = %s and status = 'open' returning id""",
            (comic_id,),
        )
        return len(await cur.fetchall())


async def close_round(pool: AsyncConnectionPool, round_id: uuid.UUID) -> bool:
    """Test mode: stop taking ideas now, so the next tick starts making the pages."""
    async with pool.connection() as conn:
        cur = await conn.execute(
            """update public.rounds
                  set opens_at = least(opens_at, now() - interval '1 minute'), closes_at = now()
                where id = %s and status = 'open' returning true""",
            (round_id,),
        )
        return await cur.fetchone() is not None
