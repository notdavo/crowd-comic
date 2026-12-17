"""Schema, RLS and the PgSubmissions repository against a real Postgres (V5, #73)."""

import asyncio
import uuid
from collections.abc import AsyncIterator, Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from crowdcomic.ai.types import Moderation
from crowdcomic.db.submissions import MAX_REJECTIONS_PER_ROUND, Mine, PgSubmissions, SubmitError
from crowdcomic.ideas import clean_idea
from crowdcomic.moderation.policy import judge, pending
from tests.test_comics_db import as_role, seed_as, slug
from tests.test_users_db import add_auth_user

pytestmark = pytest.mark.integration


def open_round(conn: psycopg.Connection) -> uuid.UUID:
    res = seed_as(conn, slug())
    assert res.round_id is not None
    return res.round_id


OK = judge(Moderation(False, {"violence": 0.02}))
REJECT = judge(Moderation(True, {"hate": 0.99}))
LATER = pending("ai_disabled")


def add_idea(
    conn: psycopg.Connection,
    round_id: uuid.UUID,
    user: uuid.UUID,
    body: str,
    status: str = "accepted",
) -> None:
    idea = clean_idea(body, 280)
    conn.execute(
        """insert into public.submissions (round_id, user_id, body, body_norm, status, ip_hash)
           values (%s, %s, %s, %s, %s, 'h')""",
        (round_id, user, idea.body, idea.body_norm, status),
    )


def test_one_idea_per_user_per_round(conn: psycopg.Connection) -> None:
    rid, me = open_round(conn), add_auth_user(conn)
    add_idea(conn, rid, me, "Mia opens the hatch")
    with pytest.raises(psycopg.errors.UniqueViolation) as exc:
        add_idea(conn, rid, me, "Bolt closes the hatch")
    assert exc.value.diag.constraint_name == "submissions_one_live_per_user"


def test_rejected_ideas_hold_neither_the_slot_nor_the_words(conn: psycopg.Connection) -> None:
    rid, me, other = open_round(conn), add_auth_user(conn), add_auth_user(conn)
    add_idea(conn, rid, me, "Mia opens the hatch", "rejected")
    add_idea(conn, rid, me, "Mia opens the hatch again", "rejected")
    add_idea(conn, rid, other, "Mia opens the hatch")  # same words, the first was rejected
    add_idea(conn, rid, me, "Bolt closes the hatch", "needs_review")  # in play: holds the slot
    with pytest.raises(psycopg.errors.UniqueViolation):
        add_idea(conn, rid, me, "Bolt waves goodbye")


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
    assert await repo.get_mine(res.round_id, me) == Mine(None, 0)
    rec = await repo.create(res.round_id, me, clean_idea("Mia opens the hatch", 280), "h1", OK)
    assert (rec.body, rec.status, rec.round_id) == ("Mia opens the hatch", "accepted", res.round_id)
    assert await repo.get_mine(res.round_id, me) == Mine(rec, 0)

    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, clean_idea("Bolt closes the hatch", 280), "h1", OK)
    assert exc.value.code == "already_submitted"
    # Same user, same words: still "already submitted", not "duplicate".
    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, clean_idea("Mia opens the hatch", 280), "h1", OK)
    assert exc.value.code == "already_submitted"

    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, user(), clean_idea("MIA opens the hatch.", 280), None, OK)
    assert exc.value.code == "duplicate"


async def test_repo_round_checks(pool: AsyncConnectionPool, world: Any, database_url: str) -> None:
    res, user = world
    repo, me, idea = PgSubmissions(pool), user(), clean_idea("Mia opens the hatch", 280)
    with pytest.raises(SubmitError) as exc:
        await repo.create(uuid.uuid4(), me, idea, None, OK)
    assert exc.value.code == "round_not_found"

    with psycopg.connect(database_url, autocommit=True) as c:  # past its close, still 'open'
        c.execute(
            "update public.rounds set opens_at = now() - interval '2 days',"
            " closes_at = now() - %s where id = %s",
            (timedelta(seconds=1), res.round_id),
        )
    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, idea, None, OK)
    assert exc.value.code == "round_closed"

    with psycopg.connect(database_url, autocommit=True) as c:
        c.execute(
            "update public.rounds set closes_at = now() + interval '1 hour', status = 'closed'"
            " where id = %s",
            (res.round_id,),
        )
    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, idea, None, OK)
    assert exc.value.code == "round_closed"


async def test_concurrent_submits_store_exactly_one(pool: AsyncConnectionPool, world: Any) -> None:
    """Ten parallel requests from one user (several tabs, a script): one wins, nine get 409."""
    res, user = world
    repo, me = PgSubmissions(pool), user()
    ideas = [clean_idea(f"Idea number {i} for the page", 280) for i in range(10)]
    results = await asyncio.gather(
        *(repo.create(res.round_id, me, idea, None, OK) for idea in ideas), return_exceptions=True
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


async def test_repo_rejections_free_the_slot_until_the_cap(
    pool: AsyncConnectionPool, world: Any, database_url: str
) -> None:
    res, user = world
    repo, me = PgSubmissions(pool), user()
    for n in range(MAX_REJECTIONS_PER_ROUND):
        idea = clean_idea(f"Bad idea {n} here", 280)
        rec = await repo.create(res.round_id, me, idea, None, REJECT)
        assert (rec.status, rec.reason) == ("rejected", "hate")
        slot = await repo.slot(res.round_id, me)
        assert (slot.round, slot.has_live, slot.rejections) == ("open", False, n + 1)
    mine = await repo.get_mine(res.round_id, me)
    assert mine.rejections == MAX_REJECTIONS_PER_ROUND
    assert mine.record is not None and mine.record.body == "Bad idea 2 here"  # the latest

    # The insert itself enforces the cap (a request that slipped past the precheck).
    with pytest.raises(SubmitError) as exc:
        await repo.create(res.round_id, me, clean_idea("A fine idea now", 280), None, OK)
    assert exc.value.code == "no_attempts_left"

    with psycopg.connect(database_url) as c:
        row = c.execute(
            "select moderation, moderated_at is not null from public.submissions"
            " where user_id = %s order by created_at limit 1",
            (me,),
        ).fetchone()
    assert row is not None
    assert row[0]["decision"] == "rejected" and row[0]["reason"] == "hate" and row[1]


async def test_repo_idea_in_play_wins_over_rejected_ones(
    pool: AsyncConnectionPool, world: Any
) -> None:
    res, user = world
    repo, me = PgSubmissions(pool), user()
    await repo.create(res.round_id, me, clean_idea("Bad idea first", 280), None, REJECT)
    good = await repo.create(res.round_id, me, clean_idea("Mia opens the hatch", 280), None, OK)
    assert good.reason is None
    assert await repo.get_mine(res.round_id, me) == Mine(good, 1)
    assert (await repo.slot(res.round_id, me)).has_live


async def test_repo_pending_moderation_round_trip(pool: AsyncConnectionPool, world: Any) -> None:
    res, user = world
    repo, a, b = PgSubmissions(pool), user(), user()
    first = await repo.create(res.round_id, a, clean_idea("Mia opens the hatch", 280), None, LATER)
    second = await repo.create(res.round_id, b, clean_idea("Bolt says hi", 280), None, LATER)
    assert first.status == "needs_review"

    waiting = [p.id for p in await repo.pending_moderation(500) if p.round_id == res.round_id]
    assert waiting == [first.id, second.id]  # oldest first

    assert await repo.record_verdict(first.id, OK)
    assert await repo.record_verdict(second.id, REJECT)
    assert not await repo.record_verdict(first.id, REJECT)  # only once
    waiting = [p.id for p in await repo.pending_moderation(500) if p.round_id == res.round_id]
    assert waiting == []
    assert (await repo.get_mine(res.round_id, a)).record.status == "accepted"  # type: ignore[union-attr]
    later = (await repo.get_mine(res.round_id, b)).record
    assert later is not None and (later.status, later.reason) == ("rejected", "hate")
    # A late rejection frees b's slot like any other.
    assert not (await repo.slot(res.round_id, b)).has_live
