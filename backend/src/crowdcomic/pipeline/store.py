"""The pipeline's SQL (V9 #77, V10 #78, lettered pages #12). The `rounds` table is the job queue.

A tick claims one round with `FOR UPDATE SKIP LOCKED` and stamps it with a lease (`lease_id`,
`locked_until`). Every later write for that step names the lease, so a worker whose lease ran out
(and whose round another tick took over) changes nothing. Steps are idempotent: re-running one
after a crash redoes the same work and overwrites the same rows."""

import json
import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

import psycopg
from psycopg.rows import class_row, dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from crowdcomic.pipeline.cluster import Group, Idea
from crowdcomic.pipeline.review import ReviewItem, ReviewVerdict, StoryContext
from crowdcomic.pipeline.script import CastMember, CrowdGroup, PastPage, ScriptContext
from crowdcomic.rounds import next_close_at

# States a tick can work on (the rest are done, or wait for a person).
WORKABLE = (
    "closed",
    "reviewing",
    "clustering",
    "scripting",
    "illustrating",
    "publishing",
    "waiting_budget",
)
LEASE_SECONDS = 300
BUDGET_WAIT_MINUTES = 30
MAX_ATTEMPTS = 5


@dataclass(frozen=True)
class Claimed:
    id: uuid.UUID
    comic_id: uuid.UUID
    target_page_number: int
    status: str
    attempts: int
    lease_id: uuid.UUID
    script: dict[str, Any] | None = None
    script_attempts: int = 0
    panel_art: dict[str, Any] = field(default_factory=dict)  # page number → art progress
    page_count: int = 1


@dataclass(frozen=True)
class PublishedPage:
    page_number: int
    caption: str
    summary: str
    image_path: str
    width: int
    height: int
    alt_text: str
    transcript: list[dict[str, Any]]


@dataclass(frozen=True)
class StoredIdea:
    idea: Idea
    embedding: list[float] | None


_CLAIM = """
with c as (
  select id from public.rounds
   where status = any(%(workable)s::public.round_status[])
     and (locked_until is null or locked_until < now())
     and (next_attempt_at is null or next_attempt_at <= now())
     and (%(only)s::uuid is null or id = %(only)s::uuid)
   order by closes_at, id
   limit 1
   for update skip locked
)
update public.rounds r
   set locked_until = now() + make_interval(secs => %(lease)s),
       lease_id = gen_random_uuid(),
       status = case when r.status = 'waiting_budget'
                     then coalesce(r.resume_status, 'reviewing') else r.status end
  from c
 where r.id = c.id
returning r.id, r.comic_id, r.target_page_number, r.status::text as status, r.attempts,
          r.lease_id, r.script, r.script_attempts, r.panel_art, r.page_count
"""


def _vector(v: Sequence[float]) -> str:
    return "[" + ",".join(repr(float(x)) for x in v) + "]"


class PgPipeline:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    # --- queue -----------------------------------------------------------------------------------

    async def close_due(self, only_round: uuid.UUID | None = None) -> list[uuid.UUID]:
        """Open rounds past their close become `closed`. No more ideas are taken after this."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """update public.rounds set status = 'closed'
                    where status = 'open' and closes_at <= now()
                      and (%(only)s::uuid is null or id = %(only)s::uuid)
                returning id""",
                {"only": only_round},
            )
            return [row[0] for row in await cur.fetchall()]

    async def claim(self, only_round: uuid.UUID | None = None) -> Claimed | None:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(Claimed))
            await cur.execute(
                _CLAIM, {"workable": list(WORKABLE), "only": only_round, "lease": LEASE_SECONDS}
            )
            return await cur.fetchone()

    async def advance(self, r: Claimed, status: str) -> bool:
        """The step succeeded: move on, reset the retry bookkeeping, drop the lease."""
        async with self._pool.connection() as conn:
            return await self._advance(conn, r, status)

    @staticmethod
    async def _advance(conn: psycopg.AsyncConnection, r: Claimed, status: str) -> bool:
        cur = await conn.execute(
            """update public.rounds
                  set status = %s::public.round_status, attempts = 0, last_error = null,
                      locked_until = null, lease_id = null, next_attempt_at = null,
                      resume_status = null
                where id = %s and lease_id = %s
            returning true""",
            (status, r.id, r.lease_id),
        )
        return await cur.fetchone() is not None

    async def fail(self, r: Claimed, error: str) -> bool:
        """Give up on the round now (an attempt cap was reached): it needs a person."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """update public.rounds
                      set status = 'failed', last_error = %s, locked_until = null,
                          lease_id = null, next_attempt_at = null
                    where id = %s and lease_id = %s
                returning true""",
                (error[:500], r.id, r.lease_id),
            )
            return await cur.fetchone() is not None

    async def wait_for_budget(self, r: Claimed, code: str) -> bool:
        """No budget (or AI switched off): park the round and resume this step later."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """update public.rounds
                      set status = 'waiting_budget', resume_status = %s::public.round_status,
                          last_error = %s, locked_until = null, lease_id = null,
                          next_attempt_at = now() + make_interval(mins => %s)
                    where id = %s and lease_id = %s
                returning true""",
                (r.status, code, BUDGET_WAIT_MINUTES, r.id, r.lease_id),
            )
            return await cur.fetchone() is not None

    async def retry_later(self, r: Claimed, error: str) -> str | None:
        """The step failed: back off (10, 20, 40, 80 min) or, after MAX_ATTEMPTS, `failed`.
        Returns the round's status afterwards, or None if the lease was lost."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """update public.rounds
                      set attempts = attempts + 1, last_error = %(err)s,
                          status = case when attempts + 1 >= %(max)s then 'failed'
                                        else status end,
                          next_attempt_at = now()
                            + make_interval(mins => least(10 * power(2, attempts), 120)::int),
                          locked_until = null, lease_id = null
                    where id = %(id)s and lease_id = %(lease)s
                returning status::text""",
                {"err": error[:500], "max": MAX_ATTEMPTS, "id": r.id, "lease": r.lease_id},
            )
            row = await cur.fetchone()
            return str(row[0]) if row else None

    # --- what the steps read ---------------------------------------------------------------------

    async def live_idea_count(self, round_id: uuid.UUID) -> int:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """select count(*) from public.submissions
                    where round_id = %s and status <> 'rejected'""",
                (round_id,),
            )
            row = await cur.fetchone()
            return int(row[0]) if row else 0

    async def story(self, comic_id: uuid.UUID) -> StoryContext:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(StoryContext))
            await cur.execute(
                """select c.title, c.premise,
                          (select p.summary from public.pages p
                            where p.comic_id = c.id and p.is_published
                            order by p.page_number desc limit 1) as last_summary
                     from public.comics c where c.id = %s""",
                (comic_id,),
            )
            row = await cur.fetchone()
            if row is None:
                raise LookupError(f"comic {comic_id} not found")
            return row

    async def review_queue(self, round_id: uuid.UUID, cap: int) -> list[ReviewItem]:
        """Borderline ideas not yet reviewed, oldest first, up to what is left of the cap."""
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(ReviewItem))
            await cur.execute(
                """select id, body from public.submissions
                    where round_id = %(r)s and status = 'needs_review'
                      and moderated_at is not null and not (moderation ? 'review')
                    order by created_at, id
                    limit greatest(0, %(cap)s - (
                      select count(*) from public.submissions
                       where round_id = %(r)s and moderation ? 'review'))""",
                {"r": round_id, "cap": cap},
            )
            return await cur.fetchall()

    async def record_review(
        self,
        round_id: uuid.UUID,
        verdicts: list[ReviewVerdict],
        skipped: list[uuid.UUID],
        why_skipped: str,
    ) -> None:
        """Apply the reviewer's verdicts. Skipped ideas stay `needs_review` (out of this round)
        but are marked, so the cap counts them and they are not sent again."""
        async with self._pool.connection() as conn, conn.transaction():
            for v in verdicts:
                status = "accepted" if v.decision == "accept" else "rejected"
                review: dict[str, Any] = {"decision": v.decision, "reason": v.reason}
                await conn.execute(
                    """update public.submissions
                          set status = %s::public.submission_status,
                              moderation = coalesce(moderation, '{}'::jsonb)
                                || jsonb_build_object('review', %s::jsonb)
                                || case when %s then jsonb_build_object('reason', %s::text)
                                        else '{}'::jsonb end
                        where id = %s and round_id = %s and status = 'needs_review'""",
                    (status, Jsonb(review), status == "rejected", v.reason, v.id, round_id),
                )
            if skipped:
                await conn.execute(
                    """update public.submissions
                          set moderation = coalesce(moderation, '{}'::jsonb)
                            || jsonb_build_object('review', jsonb_build_object('skipped', %s::text))
                        where id = any(%s) and round_id = %s and status = 'needs_review'""",
                    (why_skipped, skipped, round_id),
                )

    async def accepted_ideas(self, round_id: uuid.UUID, limit: int) -> list[StoredIdea]:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(
                """select id, user_id, body, created_at, embedding::text as embedding
                     from public.submissions
                    where round_id = %s and status = 'accepted'
                    order by created_at, id
                    limit %s""",
                (round_id, limit),
            )
            rows = await cur.fetchall()
        return [
            StoredIdea(
                idea=Idea(r["id"], r["user_id"], r["body"], r["created_at"]),
                embedding=json.loads(r["embedding"]) if r["embedding"] else None,
            )
            for r in rows
        ]

    async def save_embeddings(self, pairs: list[tuple[uuid.UUID, list[float]]]) -> None:
        async with self._pool.connection() as conn, conn.transaction():
            cur = conn.cursor()
            await cur.executemany(
                "update public.submissions set embedding = %s::extensions.vector where id = %s",
                [(_vector(v), i) for i, v in pairs],
            )

    async def save_clusters(
        self, r: Claimed, groups: list[Group], labels: list[str], next_status: str
    ) -> bool:
        """Replace the round's groups, point each idea at its group, record the winner and move
        the round on, all in one transaction under the lease."""
        async with self._pool.connection() as conn, conn.transaction():
            held = await conn.execute(
                "select 1 from public.rounds where id = %s and lease_id = %s for update",
                (r.id, r.lease_id),
            )
            if await held.fetchone() is None:
                return False
            await conn.execute(
                "update public.rounds set winning_cluster_id = null where id = %s", (r.id,)
            )
            await conn.execute(
                "update public.submissions set cluster_id = null where round_id = %s", (r.id,)
            )
            await conn.execute("delete from public.clusters where round_id = %s", (r.id,))
            winner: uuid.UUID | None = None
            for g, label in zip(groups, labels, strict=True):
                cur = await conn.execute(
                    """insert into public.clusters
                         (round_id, rank, label, unique_user_count, idea_count,
                          representative_ids)
                       values (%s, %s, %s, %s, %s, %s) returning id""",
                    (r.id, g.rank, label, g.unique_user_count, g.idea_count, g.representative_ids),
                )
                row = await cur.fetchone()
                assert row is not None
                await conn.execute(
                    "update public.submissions set cluster_id = %s where id = any(%s)",
                    (row[0], g.idea_ids),
                )
                if g.rank == 1:
                    winner = row[0]
            await conn.execute(
                "update public.rounds set winning_cluster_id = %s where id = %s", (winner, r.id)
            )
            return await self._advance(conn, r, next_status)

    # --- V10: script, art, publish ---------------------------------------------------------------

    async def script_context(self, r: Claimed) -> ScriptContext:
        """Everything the narrative model and the page prompts need for this round's pages."""
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(
                """select slug, title, premise, story_bible, story_plan, style_guide, max_pages
                     from public.comics where id = %s""",
                (r.comic_id,),
            )
            comic = await cur.fetchone()
            if comic is None:
                raise LookupError(f"comic {r.comic_id} not found")
            await cur.execute(
                """select name, coalesce(personality, '') as personality, visual_descriptor,
                          reference_image_path
                     from public.characters where comic_id = %s order by name""",
                (r.comic_id,),
            )
            cast = [CastMember(**row) for row in await cur.fetchall()]
            await cur.execute(
                """select page_number, caption, summary, transcript from public.pages
                    where comic_id = %s and is_published and page_number < %s
                    order by page_number""",
                (r.comic_id, r.target_page_number),
            )
            page_rows = await cur.fetchall()
            await cur.execute(
                """select script->>'continuity_notes' as notes from public.rounds
                    where comic_id = %s and target_page_number < %s and status = 'published'
                    order by target_page_number desc limit 1""",
                (r.comic_id, r.target_page_number),
            )
            notes_row = await cur.fetchone()
            await cur.execute(
                """select c.rank, c.label, c.unique_user_count,
                          coalesce(array(select s.body from unnest(c.representative_ids)
                                           with ordinality as u(id, n)
                                           join public.submissions s on s.id = u.id
                                          order by u.n), '{}') as ideas
                     from public.clusters c
                    where c.round_id = %s and c.rank <= 3 order by c.rank""",
                (r.id,),
            )
            groups = await cur.fetchall()
        as_group = [
            CrowdGroup(g["label"], g["unique_user_count"], list(g["ideas"])) for g in groups
        ]
        opening = r.target_page_number == 1
        if not opening and (not groups or groups[0]["rank"] != 1):
            raise LookupError(f"round {r.id} has no winning group")
        return ScriptContext(
            comic_id=r.comic_id,
            slug=comic["slug"],
            title=comic["title"],
            premise=comic["premise"],
            story_bible=comic["story_bible"] or {},
            story_plan=comic["story_plan"] or {},
            style_guide=comic["style_guide"],
            max_pages=int(comic["max_pages"]),
            page_number=r.target_page_number,
            page_count=r.page_count,
            cast=cast,
            pages=[PastPage(p["page_number"], p["caption"], p["summary"]) for p in page_rows],
            previous_page=list(page_rows[-1]["transcript"] or []) if page_rows else [],
            previous_notes=(notes_row or {}).get("notes") or "",
            winner=as_group[0] if as_group else None,
            runner_ups=as_group[1:],
        )

    async def count_script_attempt(self, r: Claimed) -> None:
        async with self._pool.connection() as conn:
            await conn.execute(
                """update public.rounds set script_attempts = script_attempts + 1
                    where id = %s and lease_id = %s""",
                (r.id, r.lease_id),
            )

    async def save_script(self, r: Claimed, script: dict[str, Any], next_status: str) -> bool:
        """Store the validated script (counting the attempt) and move on, under the lease."""
        async with self._pool.connection() as conn, conn.transaction():
            cur = await conn.execute(
                """update public.rounds
                      set script = %s, script_attempts = script_attempts + 1,
                          panel_art = '{}'::jsonb
                    where id = %s and lease_id = %s
                returning true""",
                (Jsonb(script), r.id, r.lease_id),
            )
            if await cur.fetchone() is None:
                return False
            return await self._advance(conn, r, next_status)

    async def record_panel(self, r: Claimed, index: int, entry: dict[str, Any]) -> bool:
        """Merge one panel's progress (drawn path, or a used attempt) into `panel_art`."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """update public.rounds
                      set panel_art = panel_art || jsonb_build_object(%s::text, %s::jsonb)
                    where id = %s and lease_id = %s
                returning true""",
                (str(index), Jsonb(entry), r.id, r.lease_id),
            )
            return await cur.fetchone() is not None

    async def publish(
        self,
        r: Claimed,
        *,
        pages: Sequence[PublishedPage],
        new_characters: Sequence[dict[str, Any]],
        plan_update: str,
        now: datetime,
    ) -> bool:
        """One transaction: the round's pages go live, new characters join the cast, a change to
        the hidden plan is kept, the round is `published`, a draft comic (its opening) becomes
        active, and the next round opens (or, after the last page, the comic is completed).
        Safe to repeat: pages that already exist for this round are reused, panels and
        characters are only added once, and the plan change is recorded once per round."""
        async with self._pool.connection() as conn, conn.transaction():
            held = await conn.execute(
                "select 1 from public.rounds where id = %s and lease_id = %s for update",
                (r.id, r.lease_id),
            )
            if await held.fetchone() is None:
                return False
            for pg in pages:
                await self._publish_page(conn, r, pg, now)
            for ch in new_characters:
                await conn.execute(
                    """insert into public.characters (comic_id, name, personality,
                                                      visual_descriptor)
                       values (%s, %s, %s, %s) on conflict (comic_id, name) do nothing""",
                    (r.comic_id, ch["name"], ch.get("personality") or None, ch["look"]),
                )
            if plan_update.strip():
                await conn.execute(
                    """update public.comics
                          set story_plan = jsonb_set(
                                story_plan, '{revisions}',
                                coalesce(story_plan->'revisions', '[]'::jsonb)
                                  || jsonb_build_array(jsonb_build_object(
                                       'round', %(round)s::text, 'pages', %(pages)s::text,
                                       'change', %(change)s::text)))
                        where id = %(comic)s
                          and not coalesce(story_plan->'revisions', '[]'::jsonb)
                                  @> jsonb_build_array(jsonb_build_object('round', %(round)s::text))
                    """,
                    {
                        "comic": r.comic_id,
                        "round": str(r.id),
                        "pages": "-".join(str(p.page_number) for p in pages),
                        "change": plan_update.strip(),
                    },
                )
            if not await self._advance(conn, r, "published"):
                return False
            await conn.execute(
                "update public.comics set status = 'active' where id = %s and status = 'draft'",
                (r.comic_id,),
            )
            last = max(p.page_number for p in pages)
            cur = await conn.execute(
                """update public.comics set status = 'completed'
                    where id = %s and status = 'active' and max_pages <= %s
                returning true""",
                (r.comic_id, last),
            )
            if await cur.fetchone() is None:
                await conn.execute(
                    """insert into public.rounds
                         (comic_id, target_page_number, page_count, opens_at, closes_at)
                       select c.id, %(next)s, least(%(count)s, c.max_pages - %(next)s + 1),
                              %(now)s, %(closes)s
                         from public.comics c
                        where c.id = %(comic)s and c.status = 'active'
                          and c.max_pages >= %(next)s
                          and not exists (select 1 from public.rounds o
                                           where o.comic_id = c.id and o.status = 'open')
                       on conflict (comic_id, target_page_number) do nothing""",
                    {
                        "comic": r.comic_id,
                        "next": last + 1,
                        "count": r.page_count,
                        "now": now,
                        "closes": next_close_at(now),
                    },
                )
            return True

    @staticmethod
    async def _publish_page(
        conn: psycopg.AsyncConnection, r: Claimed, pg: PublishedPage, now: datetime
    ) -> None:
        cur = await conn.execute(
            """insert into public.pages
                 (comic_id, page_number, round_id, caption, summary, layout, transcript,
                  is_published, published_at)
               values (%s, %s, %s, %s, %s, 'lettered', %s, true, %s)
               on conflict (comic_id, page_number) do nothing
               returning id""",
            (r.comic_id, pg.page_number, r.id, pg.caption, pg.summary, Jsonb(pg.transcript), now),
        )
        row = await cur.fetchone()
        if row is None:  # published before (a retry after a crash), or a clash
            cur = await conn.execute(
                "select id, round_id from public.pages where comic_id = %s and page_number = %s",
                (r.comic_id, pg.page_number),
            )
            existing = await cur.fetchone()
            if existing is None or existing[1] != r.id:
                raise RuntimeError(f"page {pg.page_number} already exists from another round")
            row = existing
        await conn.execute(
            """insert into public.panels
                 (page_id, panel_index, image_path, width, height, bubbles, alt_text)
               values (%s, 1, %s, %s, %s, '[]'::jsonb, %s)
               on conflict (page_id, panel_index) do nothing""",
            (row[0], pg.image_path, pg.width, pg.height, pg.alt_text),
        )
