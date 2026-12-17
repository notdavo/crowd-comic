"""Repository for signed-in users: profile + the auth facts the API needs (confirmed, banned)."""

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol

from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool


@dataclass(frozen=True)
class UserRecord:
    id: uuid.UUID
    email: str | None
    display_name: str | None
    role: Literal["user", "admin"]
    is_banned: bool
    confirmed: bool
    created_at: datetime


class UserRepo(Protocol):
    async def get(self, user_id: uuid.UUID) -> UserRecord | None: ...

    async def set_display_name(self, user_id: uuid.UUID, name: str) -> UserRecord | None: ...


# OAuth sign-ins set email_confirmed_at too, so one check covers both.
_SELECT = """
select p.id, u.email::text as email, p.display_name, p.role::text as role, p.is_banned,
       (u.email_confirmed_at is not null) as confirmed, p.created_at
  from public.profiles p
  join auth.users u on u.id = p.id
 where p.id = %s and u.deleted_at is null
"""


class PgUsers:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def get(self, user_id: uuid.UUID) -> UserRecord | None:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(UserRecord))
            await cur.execute(_SELECT, (user_id,))
            return await cur.fetchone()

    async def set_display_name(self, user_id: uuid.UUID, name: str) -> UserRecord | None:
        async with self._pool.connection() as conn, conn.transaction():
            await conn.execute(
                "update public.profiles set display_name = %s where id = %s", (name, user_id)
            )
            cur = conn.cursor(row_factory=class_row(UserRecord))
            await cur.execute(_SELECT, (user_id,))
            return await cur.fetchone()
