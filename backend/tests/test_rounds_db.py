"""Schema + RLS tests for rounds and the public_rounds view (V3, #71). Needs a real Postgres
with the migrations applied (dev project or CI); every test runs in a rolled-back transaction."""

import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from crowdcomic.seed.run import open_next_round
from tests.test_comics_db import add_page, as_role, seed_as, slug

pytestmark = pytest.mark.integration

NOW = datetime(2026, 12, 16, 4, 0, tzinfo=UTC)  # 14 h before 18:00 UTC


def add_round(
    conn: psycopg.Connection, comic_id: uuid.UUID, n: int, status: str = "open"
) -> uuid.UUID:
    row = conn.execute(
        "insert into public.rounds (comic_id, target_page_number, opens_at, closes_at, status)"
        " values (%s, %s, %s, %s, %s) returning id",
        (comic_id, n, NOW, NOW + timedelta(hours=8), status),
    ).fetchone()
    assert row is not None
    return row[0]


def test_seed_opens_the_round_for_page_2(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    row = conn.execute(
        "select target_page_number, status, closes_at from public.rounds where id = %s",
        (res.round_id,),
    ).fetchone()
    assert row is not None
    n, status, closes_at = row
    assert (n, status) == (2, "open")
    assert closes_at.astimezone(UTC).time().isoformat() == "18:00:00"  # D12
    # Re-running returns the same open round instead of opening another.
    assert open_next_round(conn, res.comic_id, NOW) == res.round_id


def test_open_next_round_targets_the_page_after_the_latest(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    conn.execute("delete from public.rounds where comic_id = %s", (res.comic_id,))
    add_page(conn, res.comic_id, 2, published=True)
    add_page(conn, res.comic_id, 3, published=False)  # being drawn: doesn't count
    rid = open_next_round(conn, res.comic_id, NOW)
    row = conn.execute(
        "select target_page_number, opens_at, closes_at from public.rounds where id = %s", (rid,)
    ).fetchone()
    assert row == (3, NOW, datetime(2026, 12, 16, 18, 0, tzinfo=UTC))


@pytest.mark.parametrize("status", ["draft", "paused", "completed"])
def test_no_round_for_inactive_comic(conn: psycopg.Connection, status: str) -> None:
    res = seed_as(conn, slug(), status)
    conn.execute("delete from public.rounds where comic_id = %s", (res.comic_id,))
    assert open_next_round(conn, res.comic_id, NOW) is None


def test_no_round_after_the_last_page(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    conn.execute("delete from public.rounds where comic_id = %s", (res.comic_id,))
    conn.execute("update public.comics set max_pages = 1 where id = %s", (res.comic_id,))
    assert open_next_round(conn, res.comic_id, NOW) is None


def test_one_open_round_per_comic(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())  # round for page 2 is open
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_round(conn, res.comic_id, 3)


def test_one_round_per_page(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_round(conn, res.comic_id, 2, status="closed")


def test_closed_rounds_can_coexist_with_an_open_one(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    add_round(conn, res.comic_id, 3, status="published")
    add_round(conn, res.comic_id, 4, status="failed")


def test_round_must_close_after_it_opens(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "insert into public.rounds (comic_id, target_page_number, opens_at, closes_at,"
            " status) values (%s, 3, %s, %s, 'closed')",
            (res.comic_id, NOW, NOW),
        )


def test_updated_at_is_touched(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    conn.execute("update public.rounds set updated_at = 'epoch' where id = %s", (res.round_id,))
    conn.execute("update public.rounds set attempts = 1 where id = %s", (res.round_id,))
    row = conn.execute(
        "select updated_at > now() - interval '1 minute' from public.rounds where id = %s",
        (res.round_id,),
    ).fetchone()
    assert row == (True,)


def test_page_round_fk(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
        conn.execute(
            "update public.pages set round_id = %s where id = %s", (uuid.uuid4(), res.page_id)
        )
    conn.execute("update public.pages set round_id = %s where id = %s", (res.round_id, res.page_id))


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_clients_see_rounds_of_visible_comics_with_phases(
    conn: psycopg.Connection, role: str
) -> None:
    active, done, draft = (seed_as(conn, slug(), st) for st in ("active", "completed", "draft"))
    for st, n in [("published", 3), ("waiting_budget", 4), ("failed", 5), ("scripting", 6)]:
        add_round(conn, active.comic_id, n, st)
    ours = [active.comic_id, done.comic_id, draft.comic_id]

    as_role(conn, role)
    rows = conn.execute(
        "select comic_id, target_page_number, status, phase from public.public_rounds"
        " where comic_id = any(%s) order by comic_id, target_page_number",
        (ours,),
    ).fetchall()
    by_comic: dict[uuid.UUID, list[tuple[int, str, str]]] = {}
    for comic_id, n, status, phase in rows:
        by_comic.setdefault(comic_id, []).append((n, status, phase))
    assert by_comic == {
        active.comic_id: [
            (2, "open", "open"),
            (3, "published", "completed"),
            (4, "waiting_budget", "processing"),
            (5, "failed", "processing"),
            (6, "scripting", "processing"),
        ],
        done.comic_id: [(2, "open", "open")],  # seeded while active, then completed
    }
    assert draft.comic_id not in by_comic


@pytest.mark.parametrize(
    "sql",
    [
        "select attempts from public.rounds",
        "select last_error from public.rounds",
        "select script from public.rounds",
        "select locked_until from public.rounds",
        "select * from public.rounds",
    ],
)
def test_anon_cannot_read_round_internals(conn: psycopg.Connection, sql: str) -> None:
    as_role(conn, "anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(sql)


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize(
    "sql",
    [
        "update public.rounds set closes_at = now() + interval '1 year'",
        "update public.rounds set status = 'closed'",
        "delete from public.rounds",
        "insert into public.public_rounds (comic_id, target_page_number, closes_at)"
        " values (gen_random_uuid(), 9, now())",
        "delete from public.public_rounds",
    ],
)
def test_clients_cannot_write_rounds(conn: psycopg.Connection, role: str, sql: str) -> None:
    seed_as(conn, slug())
    as_role(conn, role)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(sql)
