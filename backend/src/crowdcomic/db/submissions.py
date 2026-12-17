"""Repository for ideas (V5, #73). One idea per user per round is enforced by the database
(UNIQUE (round_id, user_id)), not by a read-then-write here, so parallel requests can't slip by."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

import psycopg
from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool

from crowdcomic.ideas import CleanIdea


@dataclass(frozen=True)
class SubmissionRecord:
    id: uuid.UUID
    round_id: uuid.UUID
    body: str
    status: Literal["accepted", "needs_review", "rejected"]
    created_at: datetime


class SubmitError(Exception):
    """Why an insert didn't happen. `code` is part of the API contract."""

    def __init__(
        self, code: Literal["round_not_found", "round_closed", "already_submitted", "duplicate"]
    ) -> None:
        super().__init__(code)
        self.code = code


class SubmissionRepo(Protocol):
    async def create(
        self, round_id: uuid.UUID, user_id: uuid.UUID, idea: CleanIdea, ip_hash: str | None
    ) -> SubmissionRecord: ...

    async def get_mine(
        self, round_id: uuid.UUID, user_id: uuid.UUID
    ) -> SubmissionRecord | None: ...


_COLS = "id, round_id, body, status::text as status, created_at"

# One statement: the round must be open and before its close at insert time.
_INSERT = f"""
insert into public.submissions (round_id, user_id, body, body_norm, status, ip_hash)
select r.id, %(user_id)s, %(body)s, %(body_norm)s, 'accepted', %(ip_hash)s
  from public.rounds r
 where r.id = %(round_id)s and r.status = 'open' and now() < r.closes_at
returning {_COLS}
"""  # noqa: S608  (constant column list, values are parameters)


class PgSubmissions:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def create(
        self, round_id: uuid.UUID, user_id: uuid.UUID, idea: CleanIdea, ip_hash: str | None
    ) -> SubmissionRecord:
        params = {
            "round_id": round_id,
            "user_id": user_id,
            "body": idea.body,
            "body_norm": idea.body_norm,
            "ip_hash": ip_hash,
        }
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(SubmissionRecord))
            try:
                await cur.execute(_INSERT, params)
            except psycopg.errors.UniqueViolation as exc:
                # Which index fires first is up to Postgres; "you already sent one" wins.
                is_dupe = exc.diag.constraint_name == "submissions_round_body_norm"
                if is_dupe and await self._get(conn, round_id, user_id) is None:
                    raise SubmitError("duplicate") from exc
                raise SubmitError("already_submitted") from exc
            row = await cur.fetchone()
            if row is not None:
                return row
            found = await conn.execute("select 1 from public.rounds where id = %s", (round_id,))
            exists = await found.fetchone() is not None
            raise SubmitError("round_closed" if exists else "round_not_found")

    async def get_mine(self, round_id: uuid.UUID, user_id: uuid.UUID) -> SubmissionRecord | None:
        async with self._pool.connection() as conn:
            return await self._get(conn, round_id, user_id)

    @staticmethod
    async def _get(
        conn: psycopg.AsyncConnection, round_id: uuid.UUID, user_id: uuid.UUID
    ) -> SubmissionRecord | None:
        cur = conn.cursor(row_factory=class_row(SubmissionRecord))
        await cur.execute(
            f"select {_COLS} from public.submissions where round_id = %s and user_id = %s",  # noqa: S608
            (round_id, user_id),
        )
        return await cur.fetchone()
