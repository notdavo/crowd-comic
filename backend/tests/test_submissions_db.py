"""Schema, RLS and the PgSubmissions repository against a real Postgres (V5, #73)."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from crowdcomic.db.submissions import PgSubmissions, SubmitError
from crowdcomic.ideas import clean_idea
from tests.test_comics_db import as_role, seed_as, slug
from tests.test_users_db import add_auth_user

pytestmark = pytest.mark.integration


def open_round(conn: psycopg.Connection) -> uuid.UUID:
    res = seed_as(conn, slug())
    assert res.round_id is not None
    return res.round_id


def add_idea(conn: psycopg.Connection, round_id: uuid.UUID, user: uuid.UUID, body: str) -> None:
    idea = clean_idea(body, 280)
    conn.execute(
        """insert into public.submissions (round_id, user_id, body, body_norm, status, ip_hash)
           values (%s, %s, %s, %s, 'accepted', 'h')""",
        (round_id, user, idea.body, idea.body_norm),
    )


def test_one_idea_per_user_per_round(conn: psycopg.Connection) -> None:
    rid, me = open_round(conn), add_auth_user(conn)
    add_idea(conn, rid, me, "Mia opens the hatch")
    with pytest.raises(psycopg.errors.UniqueViolation) as exc:
        add_idea(conn, rid, me, "Bolt closes the hatch")
    assert exc.value.diag.constraint_name == "submissions_round_id_user_id_key"


def test_same_words_once_per_round(conn: psycopg.Connection) -> None:
    rid, a, b = open_round(conn), add_auth_user(conn), add_auth_user(conn)
    add_idea(conn, rid, a, "Mia opens the hatch!")
    with pytest.raises(psycopg.errors.UniqueViolation) as exc:
        add_idea(conn, rid, b, "mia OPENS the hatch")
    assert exc.value.diag.constraint_name == "submissions_round_body_norm"


def test_rls_own_rows_and_safe_columns_only(conn: psycopg.Connection) -> None:
    rid, me, other = open_round(conn), add_auth_user(conn), add_auth_user(conn)
    add_idea(conn, rid, me, "Mia opens the hatch")
    add_idea(conn, rid, other, "Bolt closes the hatch")
    as_role(conn, "authenticated", me)
    rows = conn.execute("select user_id, body, status::text from public.submissions").fetchall()
    assert rows == [(me, "Mia opens the hatch", "accepted")]
    for col in ("ip_hash", "body_norm", "moderation", "embedding", "cluster_id"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("savepoint s")
            try:
                conn.execute(f"select {col} from public.submissions")  # noqa: S608
            finally:
                conn.execute("rollback to savepoint s")


@pytest.mark.parametrize(
    "sql",
    [
        "insert into public.submissions (round_id, user_id, body, body_norm, status)"
        " values (%(rid)s, %(me)s, 'x', 'x', 'accepted')",
        "update public.submissions set body = 'changed' where user_id = %(me)s",
        "delete from public.submissions where user_id = %(me)s",
    ],
)
def test_clients_cannot_write(conn: psycopg.Connection, sql: str) -> None:
    rid, me = open_round(conn), add_auth_user(conn)
    add_idea(conn, rid, me, "Mia opens the hatch")
    as_role(conn, "authenticated", me)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(sql, {"rid": rid, "me": me})


def test_anon_sees_nothing(conn: psycopg.Connection) -> None:
    rid, me = open_round(conn), add_auth_user(conn)
    add_idea(conn, rid, me, "Mia opens the hatch")
    as_role(conn, "anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("select id from public.submissions")


# --- PgSubmissions (async, committed). Each test cleans up its comic and users. -----------------


@pytest.fixture
async def pool(database_url: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        database_url, min_size=2, max_size=10, kwargs={"autocommit": True}
    ) as p:
        yield p


@pytest.fixture
def world(database_url: str) -> Iterator[Any]:
    """A committed active comic with an open round, plus a user factory. Removed afterwards."""
    users: list[uuid.UUID] = []
    with psycopg.connect(database_url, autocommit=True) as c:
        res = seed_as(c, slug())

    def user() -> uuid.UUID:
        with psycopg.connect(database_url, autocommit=True) as c:
            uid = add_auth_user(c)
        users.append(uid)
        return uid

    yield res, user
    with psycopg.connect(database_url, autocommit=True) as c:
        c.execute("delete from public.comics where id = %s", (res.comic_id,))
        c.execute("delete from auth.users where id = any(%s)", (users,))


async def test_repo_create_and_get(pool: AsyncConnectionPool, world: Any) -> None:
    res, user = world
    repo, me = PgSubmissions(pool), user()
    assert await repo.get_mine(res.round_id, me) is None
    rec = await repo.create(res.round_id, me, clean_idea("Mia opens the hatch", 280), "h1")
    assert (rec.body, rec.status, rec.round_id) == ("Mia opens the hatch", "accepted", res.round_id)
    assert await repo.get_mine(res.round_id, me) == rec

    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, clean_idea("Bolt closes the hatch", 280), "h1")
    assert exc.value.code == "already_submitted"
    # Same user, same words: still "already submitted", not "duplicate".
    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, clean_idea("Mia opens the hatch", 280), "h1")
    assert exc.value.code == "already_submitted"

    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, user(), clean_idea("MIA opens the hatch.", 280), None)
    assert exc.value.code == "duplicate"


async def test_repo_round_checks(pool: AsyncConnectionPool, world: Any, database_url: str) -> None:
    res, user = world
    repo, me, idea = PgSubmissions(pool), user(), clean_idea("Mia opens the hatch", 280)
    with pytest.raises(SubmitError) as exc:
        await repo.create(uuid.uuid4(), me, idea, None)
    assert exc.value.code == "round_not_found"

    with psycopg.connect(database_url, autocommit=True) as c:  # past its close, still 'open'
        c.execute(
            "update public.rounds set opens_at = now() - interval '2 days',"
            " closes_at = now() - %s where id = %s",
            (timedelta(seconds=1), res.round_id),
        )
    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, idea, None)
    assert exc.value.code == "round_closed"

    with psycopg.connect(database_url, autocommit=True) as c:
        c.execute(
            "update public.rounds set closes_at = now() + interval '1 hour', status = 'closed'"
            " where id = %s",
            (res.round_id,),
        )
    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, idea, None)
    assert exc.value.code == "round_closed"


async def test_concurrent_submits_store_exactly_one(pool: AsyncConnectionPool, world: Any) -> None:
    """Ten parallel requests from one user (several tabs, a script): one wins, nine get 409."""
    res, user = world
    repo, me = PgSubmissions(pool), user()
    ideas = [clean_idea(f"Idea number {i} for the page", 280) for i in range(10)]
    results = await asyncio.gather(
        *(repo.create(res.round_id, me, idea, None) for idea in ideas), return_exceptions=True
    )
    ok = [r for r in results if not isinstance(r, BaseException)]
    refused = [r for r in results if isinstance(r, SubmitError)]
    assert len(ok) == 1 and len(refused) == 9
    assert {e.code for e in refused} == {"already_submitted"}
    async with pool.connection() as c:
        cur = await c.execute(
            "select count(*) from public.submissions where round_id = %s and user_id = %s",
            (res.round_id, me),
        )
        assert await cur.fetchone() == (1,)
