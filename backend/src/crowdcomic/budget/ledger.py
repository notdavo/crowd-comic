"""The ai_usage ledger (V6, #74): thin wrappers over the SQL functions in the ai_usage migration.
The limits are enforced inside Postgres under an advisory lock, never by a read-then-write here."""

import uuid
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal, Protocol, cast, get_args

import psycopg
from psycopg.rows import class_row
from psycopg_pool import AsyncConnectionPool

RefusalCode = Literal["ai_disabled", "daily_budget_exhausted", "comic_budget_exhausted"]


class BudgetRefused(Exception):
    """No reservation: the call must not run. `code` says why."""

    def __init__(self, code: RefusalCode) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class BudgetState:
    ai_enabled: bool
    daily_limit: Decimal
    daily_used: Decimal
    comic_id: uuid.UUID | None
    comic_limit: Decimal | None
    comic_used: Decimal


@dataclass(frozen=True)
class Settlement:
    cost_usd: Decimal
    input_tokens: int | None = None
    output_tokens: int | None = None
    images: int | None = None
    latency_ms: int | None = None
    request_id: str | None = None
    error: str | None = None


class BudgetLedger(Protocol):
    async def reserve(
        self,
        *,
        task: str,
        provider: str,
        model: str,
        estimate_usd: Decimal,
        comic_id: uuid.UUID | None = None,
        round_id: uuid.UUID | None = None,
    ) -> int: ...

    async def settle(self, usage_id: int, s: Settlement) -> bool: ...

    async def release(self, usage_id: int, error: str | None = None) -> bool: ...

    async def state(self) -> BudgetState: ...


class PgBudgetLedger:
    def __init__(self, pool: AsyncConnectionPool) -> None:
        self._pool = pool

    async def reserve(
        self,
        *,
        task: str,
        provider: str,
        model: str,
        estimate_usd: Decimal,
        comic_id: uuid.UUID | None = None,
        round_id: uuid.UUID | None = None,
    ) -> int:
        async with self._pool.connection() as conn:
            try:
                cur = await conn.execute(
                    "select public.reserve_budget(%s, %s, %s, %s, %s, %s)",
                    (task, provider, model, estimate_usd, comic_id, round_id),
                )
            except psycopg.errors.RaiseException as exc:
                code = exc.diag.message_primary
                if code in get_args(RefusalCode):
                    raise BudgetRefused(cast(RefusalCode, code)) from exc
                raise
            row = await cur.fetchone()
            assert row is not None
            return int(row[0])

    async def settle(self, usage_id: int, s: Settlement) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute(
                "select public.settle_usage(%s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    usage_id,
                    s.cost_usd,
                    s.input_tokens,
                    s.output_tokens,
                    s.images,
                    s.latency_ms,
                    s.request_id,
                    s.error,
                ),
            )
            row = await cur.fetchone()
            return bool(row and row[0])

    async def release(self, usage_id: int, error: str | None = None) -> bool:
        async with self._pool.connection() as conn:
            cur = await conn.execute("select public.release_usage(%s, %s)", (usage_id, error))
            row = await cur.fetchone()
            return bool(row and row[0])

    async def state(self) -> BudgetState:
        async with self._pool.connection() as conn:
            cur = conn.cursor(row_factory=class_row(BudgetState))
            await cur.execute("select * from public.ai_budget_state()")
            row = await cur.fetchone()
            assert row is not None
            return row
