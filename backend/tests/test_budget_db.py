"""ai_usage + reserve/settle/release against a real Postgres (V6, #74). Each test runs in a
rolled-back transaction, so it can set its own budget in app_settings."""

import threading
import uuid
from collections.abc import AsyncIterator
from decimal import Decimal

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from crowdcomic.budget.ledger import BudgetRefused, PgBudgetLedger, Settlement
from tests.test_comics_db import as_role, seed_as, slug

pytestmark = pytest.mark.integration

ARGS = ("narrative_script", "fake", "m")


def setting(conn: psycopg.Connection, key: str, value: str) -> None:
    conn.execute("update public.app_settings set value = %s::jsonb where key = %s", (value, key))


def clean_day(conn: psycopg.Connection, daily: str = "1.0") -> None:
    """Today's ledger as seen by this transaction starts empty (rolled back afterwards)."""
    conn.execute("delete from public.ai_usage")
    setting(conn, "ai_enabled", "true")
    setting(conn, "daily_budget_usd", daily)


def reserve(conn: psycopg.Connection, estimate: str, comic: uuid.UUID | None = None) -> int:
    row = conn.execute(
        "select public.reserve_budget(%s, %s, %s, %s, %s)", (*ARGS, Decimal(estimate), comic)
    ).fetchone()
    assert row is not None
    return int(row[0])


def refused(conn: psycopg.Connection, estimate: str, comic: uuid.UUID | None = None) -> str:
    conn.execute("savepoint s")
    try:
        reserve(conn, estimate, comic)
    except psycopg.errors.RaiseException as exc:
        conn.execute("rollback to savepoint s")
        return str(exc.diag.message_primary)
    raise AssertionError("reservation was not refused")


def used_today(conn: psycopg.Connection) -> Decimal:
    row = conn.execute("select daily_used from public.ai_budget_state()").fetchone()
    assert row is not None
    return Decimal(row[0])


def test_daily_limit_counts_reserved_and_settled(conn: psycopg.Connection) -> None:
    clean_day(conn, "1.0")
    a = reserve(conn, "0.40")
    reserve(conn, "0.40")
    assert refused(conn, "0.30") == "daily_budget_exhausted"
    conn.execute("select public.settle_usage(%s, 0.05)", (a,))  # real cost came in lower
    reserve(conn, "0.30")
    assert used_today(conn) == Decimal("0.75")


def test_released_rows_free_the_budget(conn: psycopg.Connection) -> None:
    clean_day(conn, "0.5")
    a = reserve(conn, "0.5")
    assert refused(conn, "0.01") == "daily_budget_exhausted"
    assert conn.execute("select public.release_usage(%s, 'not billed')", (a,)).fetchone() == (True,)
    reserve(conn, "0.5")


def test_kill_switch(conn: psycopg.Connection) -> None:
    clean_day(conn)
    setting(conn, "ai_enabled", "false")
    assert refused(conn, "0") == "ai_disabled"
    assert conn.execute("select ai_enabled from public.ai_budget_state()").fetchone() == (False,)


def test_comic_budget(conn: psycopg.Connection) -> None:
    clean_day(conn, "100")
    comic = seed_as(conn, slug()).comic_id
    conn.execute("update public.comics set budget_usd = 1 where id = %s", (comic,))
    reserve(conn, "0.8", comic)
    assert refused(conn, "0.3", comic) == "comic_budget_exhausted"
    reserve(conn, "0.3")  # spend outside the comic is only bound by the daily limit


def test_settle_and_release_only_open_rows(conn: psycopg.Connection) -> None:
    clean_day(conn)
    a = reserve(conn, "0.1")
    assert conn.execute("select public.settle_usage(%s, 0.02, 10, 5)", (a,)).fetchone() == (True,)
    # Already settled: neither a second settle nor a release changes it.
    assert conn.execute("select public.settle_usage(%s, 0.09)", (a,)).fetchone() == (None,)
    assert conn.execute("select public.release_usage(%s)", (a,)).fetchone() == (None,)
    row = conn.execute(
        "select status::text, cost_usd, input_tokens from public.ai_usage where id = %s", (a,)
    ).fetchone()
    assert row == ("settled", Decimal("0.02"), 10)


def test_stale_reservations_count_at_estimate(conn: psycopg.Connection) -> None:
    clean_day(conn, "1.0")
    a = reserve(conn, "0.6")
    conn.execute(
        "update public.ai_usage set created_at = now() - interval '20 minutes' where id = %s", (a,)
    )
    # Open or stale, the row counts at its estimate.
    assert refused(conn, "0.5") == "daily_budget_exhausted"
    reserve(conn, "0.3")  # a successful reservation also stores the cleanup
    row = conn.execute(
        "select status::text, cost_usd, error from public.ai_usage where id = %s", (a,)
    ).fetchone()
    assert row == ("settled", Decimal("0.6"), "stale")
    assert conn.execute("select public.release_usage(%s)", (a,)).fetchone() == (None,)
    # A late report still replaces the estimate with the real cost.
    assert conn.execute("select public.settle_usage(%s, 0.1)", (a,)).fetchone() == (True,)
    reserve(conn, "0.5")  # 0.1 + 0.3 + 0.5


def test_bad_estimate(conn: psycopg.Connection) -> None:
    clean_day(conn)
    with pytest.raises(psycopg.errors.InvalidParameterValue):
        reserve(conn, "-1")


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_clients_have_no_access(conn: psycopg.Connection, role: str) -> None:
    clean_day(conn)
    as_role(conn, role, uuid.uuid4() if role == "authenticated" else None)
    for sql in (
        "select * from public.ai_usage",
        "select public.reserve_budget('t', 'p', 'm', 0)",
        "select public.release_usage(1)",
        "select public.settle_usage(1, 0)",
        "select * from public.ai_budget_state()",
    ):
        conn.execute("savepoint s")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(sql)
        conn.execute("rollback to savepoint s")


def test_reservations_are_serialized(database_url: str) -> None:
    """While one transaction holds a reservation open, a second one waits on the lock instead
    of reading a sum that doesn't include it yet."""
    with psycopg.connect(database_url) as a, psycopg.connect(database_url) as b:
        with a.transaction(force_rollback=True):
            a.execute("delete from public.ai_usage")
            a.execute("update public.app_settings set value = 'true' where key = 'ai_enabled'")
            reserve(a, "0")  # holds the advisory lock until a's transaction ends
            outcome: list[str] = []

            def second() -> None:
                try:
                    with b.transaction(force_rollback=True):
                        b.execute("set local lock_timeout = '300ms'")
                        reserve(b, "0")
                        outcome.append("reserved")
                except psycopg.errors.LockNotAvailable:
                    outcome.append("waited")

            t = threading.Thread(target=second)
            t.start()
            t.join(5)
        assert outcome == ["waited"]


@pytest.fixture
async def ledger(database_url: str) -> AsyncIterator[PgBudgetLedger]:
    async with AsyncConnectionPool(
        database_url, min_size=1, max_size=1, kwargs={"autocommit": True}, open=False
    ) as pool:
        yield PgBudgetLedger(pool)


async def test_pg_ledger_round_trip(ledger: PgBudgetLedger) -> None:
    """Commits for real (tiny $0 rows, task `test_*`), then deletes what it wrote."""
    task = f"test_{uuid.uuid4().hex[:8]}"
    ids: list[int] = []
    try:
        a = await ledger.reserve(task=task, provider="fake", model="m", estimate_usd=Decimal(0))
        b = await ledger.reserve(task=task, provider="fake", model="m", estimate_usd=Decimal(0))
        ids += [a, b]
        assert await ledger.settle(a, Settlement(cost_usd=Decimal(0), output_tokens=3))
        assert await ledger.release(b, "not billed")
        assert not await ledger.release(b)
        state = await ledger.state()
        assert isinstance(state.ai_enabled, bool) and state.daily_limit >= 0
        with pytest.raises(BudgetRefused) as exc:
            await ledger.reserve(task=task, provider="fake", model="m", estimate_usd=Decimal(10**4))
        assert exc.value.code == "daily_budget_exhausted"
    finally:
        async with ledger._pool.connection() as c:
            await c.execute("delete from public.ai_usage where task = %s", (task,))
