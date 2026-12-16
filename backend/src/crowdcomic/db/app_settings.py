"""Repository for the app_settings table (key -> jsonb value)."""

from collections.abc import Sequence
from typing import Any, Protocol

from psycopg_pool import AsyncConnectionPool


class SettingsReader(Protocol):
    async def get_many(self, keys: Sequence[str]) -> dict[str, Any]: ...


class PgAppSettings:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def get_many(self, keys: Sequence[str]) -> dict[str, Any]:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "select key, value from public.app_settings where key = any(%s)",
                (list(keys),),
            )
            return {key: value for key, value in await cur.fetchall()}
