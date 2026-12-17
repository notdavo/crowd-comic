"""Repository for ideas (V5 #73, V7 #75). The database enforces one idea per user per round:
a partial unique index over the ideas still in play (anything not rejected), so parallel requests
can't slip by. A rejected idea is kept, frees the slot, and counts toward the per-round cap (D6)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol

import psycopg
from psycopg.rows import class_row, dict_row
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from crowdcomic.ideas import CleanIdea
from crowdcomic.moderation.policy import Verdict
from crowdcomic.moderation.service import PendingIdea

# D6: a rejected idea doesn't use the slot, but after this many in one round it does.
MAX_REJECTIONS_PER_ROUND = 3

Status = Literal["accepted", "needs_review", "rejected"]


@dataclass(frozen=True)
class SubmissionRecord:
    id: uuid.UUID
    round_id: uuid.UUID
    body: str
    status: Status
    created_at: datetime
    # Moderation reason code, only for a rejected idea.
    reason: str | None = None
    # Rank of the idea's group once the round is clustered (V9); 1 = the crowd's choice.
    cluster_rank: int | None = None


@dataclass(frozen=True)
class Mine:
    """The user's idea for a round: the one in play, else their latest rejected one, else None."""

    record: SubmissionRecord | None
    rejections: int


@dataclass(frozen=True)
class Slot:
    round: Literal["open", "closed", "missing"]
    has_live: bool
    rejections: int


SubmitErrorCode = Literal[
    "round_not_found", "round_closed", "already_submitted", "duplicate", "no_attempts_left"
]


class SubmitError(Exception):
    """Why an insert didn't happen. `code` is part of the API contract."""

    def __init__(self, code: SubmitErrorCode) -> None:
        super().__init__(code)
        self.code: SubmitErrorCode = code


class SubmissionRepo(Protocol):
    async def slot(self, round_id: uuid.UUID, user_id: uuid.UUID) -> Slot: ...

    async def create(
        self,
        round_id: uuid.UUID,
        user_id: uuid.UUID,
        idea: CleanIdea,
        ip_hash: str | None,
        verdict: Verdict,
    ) -> SubmissionRecord: ...

    async def get_mine(self, round_id: uuid.UUID, user_id: uuid.UUID) -> Mine: ...

    async def pending_moderation(
        self, limit: int, round_id: uuid.UUID | None = None
    ) -> list[PendingIdea]: ...

    async def record_verdict(self, submission_id: uuid.UUID, verdict: Verdict) -> bool: ...


_COLS = (
    "id, round_id, body, status::text as status, created_at,"
    " case when status = 'rejected' then moderation->>'reason' end as reason"
)

# One statement: the round must be open and before its close, and the user under the rejection
# cap, at insert time.
_INSERT = f"""
insert into public.submissions
  (round_id, user_id, body, body_norm, status, moderation, moderated_at, ip_hash)
select r.id, %(user_id)s, %(body)s, %(body_norm)s, %(status)s::public.submission_status,
       %(moderation)s, case when %(moderated)s then now() end, %(ip_hash)s
  from public.rounds r
 where r.id = %(round_id)s and r.status = 'open' and now() < r.closes_at
   and (select count(*) from public.submissions s
         where s.round_id = r.id and s.user_id = %(user_id)s and s.status = 'rejected')
       < %(max_rejections)s
returning {_COLS}
"""  # noqa: S608  (constant column list, values are parameters)

_SLOT = """
select r.status = 'open' and now() < r.closes_at as is_open,
       exists (select 1 from public.submissions s
                where s.round_id = r.id and s.user_id = %(user_id)s
                  and s.status <> 'rejected') as has_live,
       (select count(*) from public.submissions s
         where s.round_id = r.id and s.user_id = %(user_id)s
           and s.status = 'rejected')::int as rejections
  from public.rounds r
 where r.id = %(round_id)s
"""

_MINE = f"""
select {_COLS},
       (select c.rank::int from public.clusters c where c.id = submissions.cluster_id)
         as cluster_rank,
       (count(*) filter (where status = 'rejected') over ())::int as rejections
  from public.submissions
 where round_id = %s and user_id = %s
 order by (status <> 'rejected') desc, created_at desc
 limit 1
"""  # noqa: S608


class PgSubmissions:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def slot(self, round_id: uuid.UUID, user_id: uuid.UUID) -> Slot:
        async with self._pool.connection() as conn:
            return await self._slot(conn, round_id, user_id)

    async def create(
        self,
        round_id: uuid.UUID,
        user_id: uuid.UUID,
        idea: CleanIdea,
        ip_hash: str | None,
        verdict: Verdict,
    ) -> SubmissionRecord:
        params: dict[str, Any] = {
            "round_id": round_id,
            "user_id": user_id,
            "body": idea.body,
            "body_norm": idea.body_norm,
            "status": verdict.status,
            "moderation": Jsonb(verdict.record),
            "moderated": verdict.moderated,
            "ip_hash": ip_hash,
            "max_rejections": MAX_REJECTIONS_PER_ROUND,
        }
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(SubmissionRecord))
            try:
                await cur.execute(_INSERT, params)
            except psycopg.errors.UniqueViolation as exc:
                # Which index fires first is up to Postgres; "you already sent one" wins.
                is_dupe = exc.diag.constraint_name == "submissions_round_body_norm"
                if is_dupe and not (await self._slot(conn, round_id, user_id)).has_live:
                    raise SubmitError("duplicate") from exc
                raise SubmitError("already_submitted") from exc
            row = await cur.fetchone()
            if row is not None:
                return row
            slot = await self._slot(conn, round_id, user_id)
            if slot.round == "missing":
                raise SubmitError("round_not_found")
            if slot.round == "closed":
                raise SubmitError("round_closed")
            raise SubmitError("no_attempts_left")

    async def get_mine(self, round_id: uuid.UUID, user_id: uuid.UUID) -> Mine:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=dict_row)
            await cur.execute(_MINE, (round_id, user_id))
            row = await cur.fetchone()
        if row is None:
            return Mine(record=None, rejections=0)
        rejections = int(row.pop("rejections"))
        return Mine(record=SubmissionRecord(**row), rejections=rejections)

    async def pending_moderation(
        self, limit: int, round_id: uuid.UUID | None = None
    ) -> list[PendingIdea]:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(PendingIdea))
            await cur.execute(
                """select id, round_id, body from public.submissions
                    where status = 'needs_review' and moderated_at is null
                      and (%(r)s::uuid is null or round_id = %(r)s::uuid)
                    order by created_at limit %(limit)s""",
                {"r": round_id, "limit": limit},
            )
            return await cur.fetchall()

    async def record_verdict(self, submission_id: uuid.UUID, verdict: Verdict) -> bool:
        """Store a late first-pass verdict. Only touches an idea still waiting for one."""
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                """update public.submissions
                      set status = %s::public.submission_status, moderation = %s,
                          moderated_at = now()
                    where id = %s and status = 'needs_review' and moderated_at is null
                returning true""",
                (verdict.status, Jsonb(verdict.record), submission_id),
            )
            return await cur.fetchone() is not None

    @staticmethod
    async def _slot(conn: psycopg.AsyncConnection, round_id: uuid.UUID, user_id: uuid.UUID) -> Slot:
        cur = conn.cursor(row_factory=dict_row)
        await cur.execute(_SLOT, {"round_id": round_id, "user_id": user_id})
        row = await cur.fetchone()
        if row is None:
            return Slot(round="missing", has_live=False, rejections=0)
        return Slot(
            round="open" if row["is_open"] else "closed",
            has_live=bool(row["has_live"]),
            rejections=int(row["rejections"]),
        )
