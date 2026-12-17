"""V9 (#77) against a real Postgres: the clusters table's RLS, and the tick moving a closed round
through reviewing and clustering with fake AI ($0). Committed data, removed after each test;
every tick is limited to the test's own round."""

import dataclasses
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

import psycopg
import pytest
from psycopg.types.json import Jsonb
from psycopg_pool import AsyncConnectionPool

from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import AI, fake_adapters
from crowdcomic.budget.guard import BudgetGuard
from crowdcomic.budget.ledger import PgBudgetLedger
from crowdcomic.db.submissions import PgSubmissions
from crowdcomic.ideas import clean_idea
from crowdcomic.pipeline.store import PgPipeline
from crowdcomic.pipeline.tick import Pipeline
from tests.conftest import FakeLedger, FakeSettingsReader
from tests.test_comics_db import as_role, seed_as, slug
from tests.test_users_db import add_auth_user

pytestmark = pytest.mark.integration


# --- RLS (rolled back) -------------------------------------------------------------------------


def add_cluster(conn: psycopg.Connection, round_id: uuid.UUID, rank: int = 1) -> None:
    conn.execute(
        """insert into public.clusters (round_id, rank, label, unique_user_count, idea_count)
           values (%s, %s, 'Mia befriends the robot', 3, 3)""",
        (round_id, rank),
    )


def test_clusters_are_public_only_after_the_round_closes(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    assert res.round_id is not None
    add_cluster(conn, res.round_id)
    conn.execute("savepoint s")
    as_role(conn, "anon")
    sql = "select label, unique_user_count from public.clusters where round_id = %s"
    assert conn.execute(sql, (res.round_id,)).fetchall() == []  # still open
    conn.execute("rollback to savepoint s")
    conn.execute("update public.rounds set status = 'scripting' where id = %s", (res.round_id,))
    for role in ("anon", "authenticated"):
        conn.execute("savepoint s")
        as_role(conn, role, uuid.uuid4() if role == "authenticated" else None)
        rows = conn.execute(sql, (res.round_id,)).fetchall()
        assert rows == [("Mia befriends the robot", 3)]
        conn.execute("rollback to savepoint s")


def test_hidden_comics_hide_their_clusters(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug(), status="draft")
    assert res.round_id is not None
    conn.execute("update public.rounds set status = 'scripting' where id = %s", (res.round_id,))
    add_cluster(conn, res.round_id)
    as_role(conn, "anon")
    rows = conn.execute("select id from public.clusters where round_id = %s", (res.round_id,))
    assert rows.fetchall() == []


@pytest.mark.parametrize(
    "sql",
    [
        "select representative_ids from public.clusters",
        "insert into public.clusters (round_id, rank, label, unique_user_count, idea_count)"
        " values (gen_random_uuid(), 1, 'x', 1, 1)",
        "update public.clusters set label = 'x'",
        "delete from public.clusters",
        "select lease_id from public.rounds",
    ],
)
def test_clients_cannot_write_or_read_internals(conn: psycopg.Connection, sql: str) -> None:
    as_role(conn, "anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(sql)


# --- the tick (committed) ---------------------------------------------------------------------


@pytest.fixture
async def pool(database_url: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        database_url, min_size=1, max_size=5, kwargs={"autocommit": True}
    ) as p:
        yield p


@dataclasses.dataclass
class World:
    url: str
    comic_id: uuid.UUID
    round_id: uuid.UUID
    users: list[uuid.UUID]

    def sql(self, query: str, params: Any = None) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.url, autocommit=True) as c:
            cur = c.execute(query, params)
            return cur.fetchall() if cur.description else []

    def idea(self, body: str, status: str = "accepted", moderation: Any = None) -> uuid.UUID:
        with psycopg.connect(self.url, autocommit=True) as c:
            uid = add_auth_user(c)
            self.users.append(uid)
            idea = clean_idea(body, 280)
            moderated = moderation is None or "pending" not in moderation
            row = c.execute(
                """insert into public.submissions
                     (round_id, user_id, body, body_norm, status, moderation, moderated_at)
                   values (%s, %s, %s, %s, %s, %s, case when %s then now() end) returning id""",
                (
                    self.round_id,
                    uid,
                    idea.body,
                    idea.body_norm,
                    status,
                    Jsonb(moderation or {"decision": status}),
                    moderated,
                ),
            ).fetchone()
            assert row is not None
            return uuid.UUID(str(row[0]))

    def close(self) -> None:
        self.sql(
            """update public.rounds set opens_at = now() - interval '2 days',
                      closes_at = now() - interval '1 minute' where id = %s""",
            (self.round_id,),
        )

    def round(self) -> tuple[Any, ...]:
        [row] = self.sql(
            """select status::text, attempts, last_error, lease_id, next_attempt_at,
                      resume_status::text, winning_cluster_id
                 from public.rounds where id = %s""",
            (self.round_id,),
        )
        return row


@pytest.fixture
def world(database_url: str) -> Iterator[World]:
    with psycopg.connect(database_url, autocommit=True) as c:
        res = seed_as(c, slug())
    assert res.round_id is not None
    w = World(database_url, res.comic_id, res.round_id, [])
    yield w
    w.sql("delete from public.comics where id = %s", (w.comic_id,))
    w.sql("delete from auth.users where id = any(%s)", (w.users,))


def pipeline(pool: AsyncConnectionPool, ai: AI | None = None, **settings: Any) -> Pipeline:
    if ai is None:
        r = ModelRouter.load()
        ai = AI(r, BudgetGuard(PgBudgetLedger(pool), r, "fake", free=True), fake_adapters())
    reader = FakeSettingsReader({"tick_enabled": True} | settings)
    return Pipeline(PgPipeline(pool), PgSubmissions(pool), ai, reader)


async def run_until_stuck(p: Pipeline, w: World, limit: int = 6) -> list[str]:
    """Tick until nothing happens, or the round reaches `scripting` (V10 is test_publish_db)."""
    steps = []
    for _ in range(limit):
        report = await p.tick(only_round=w.round_id)
        if report.round_id is None:
            break
        steps.append(f"{report.step}->{report.status}")
        if report.status == "scripting":
            break
    return steps


async def test_a_closed_round_is_reviewed_clustered_and_ranked(
    pool: AsyncConnectionPool, world: World
) -> None:
    w = world
    door = [
        w.idea("The robot finds a secret door in the tower"),
        w.idea("Bolt the robot opens the secret door"),
        w.idea(
            "A secret door appears and the robot walks in",
            "needs_review",
            {"decision": "needs_review", "triggers": ["violence"]},
        ),
    ]
    cake = [w.idea("Mia bakes a giant cake for the robot"), w.idea("Mia bakes a cake")]
    lone = w.idea("A storm floods the whole city tonight")
    harm = w.idea("Something fake-harm happens", "needs_review", {"decision": "needs_review"})
    later = w.idea("The robot opens a secret door in the tower", "needs_review", {"pending": "x"})
    w.close()

    steps = await run_until_stuck(pipeline(pool), w)
    assert steps == ["closed->reviewing", "reviewing->clustering", "clustering->scripting"]

    status, attempts, err, lease, _, _, winner = w.round()
    assert (status, attempts, err, lease) == ("scripting", 0, None, None)
    statuses = dict(
        w.sql("select id, status::text from public.submissions where round_id = %s", (w.round_id,))
    )
    assert statuses[door[2]] == "accepted"  # the fake reviewer passed it
    assert statuses[harm] == "rejected"
    assert statuses[later] == "accepted"  # first pass ran in the reviewing step

    clusters = w.sql(
        """select id, rank, label, unique_user_count, idea_count, cardinality(representative_ids)
             from public.clusters where round_id = %s order by rank""",
        (w.round_id,),
    )
    ranks = [(c[1], c[3]) for c in clusters]
    assert ranks[0] == (1, 4)  # door: 3 ideas + the late one, four people
    assert clusters[0][0] == winner
    assert clusters[0][2].startswith("Fake label:")
    assert sorted(c[3] for c in clusters) == [1, 2, 4]  # cake (2), storm (1)
    members = dict(
        w.sql(
            """select s.id, c.rank from public.submissions s join public.clusters c
             on c.id = s.cluster_id where s.round_id = %s""",
            (w.round_id,),
        )
    )
    assert {members[i] for i in [*door, later]} == {1}
    assert members[cake[0]] == members[cake[1]] != 1
    assert lone in members and harm not in members
    assert w.sql(
        "select count(*) from public.submissions where round_id = %s and status = 'accepted'"
        " and embedding is null",
        (w.round_id,),
    ) == [(0,)]
    used = w.sql(
        "select task, provider, cost_usd from public.ai_usage where round_id = %s order by id",
        (w.round_id,),
    )
    assert {t for t, _, _ in used} >= {
        "moderation",
        "borderline_review",
        "embedding",
        "cluster_label",
    }
    assert all(p == "fake" and c == 0 for _, p, c in used)  # fake mode never spends


async def test_a_round_without_ideas_ends_as_no_ideas(
    pool: AsyncConnectionPool, world: World
) -> None:
    world.idea("Rejected one", "rejected")
    world.close()
    assert await run_until_stuck(pipeline(pool), world) == ["closed->no_ideas"]


async def test_open_rounds_are_left_alone(pool: AsyncConnectionPool, world: World) -> None:
    world.idea("The robot dances")
    report = await pipeline(pool).tick(only_round=world.round_id)
    assert report.outcome == "idle" and report.closed == []
    assert world.round()[0] == "open"


async def test_no_budget_parks_the_round_and_resumes_the_same_step(
    pool: AsyncConnectionPool, world: World
) -> None:
    world.idea("The robot dances")
    world.close()
    p = pipeline(pool)
    await p.tick(only_round=world.round_id)  # closed -> reviewing (no AI needed)
    await p.tick(only_round=world.round_id)  # reviewing -> clustering (nothing to review)

    ledger, r = FakeLedger(), ModelRouter.load()
    ledger.refuse = "daily_budget_exhausted"
    broke = AI(r, BudgetGuard(ledger, r), fake_adapters())
    report = await pipeline(pool, broke).tick(only_round=world.round_id)
    assert (report.outcome, report.detail["reason"]) == ("waiting_budget", "daily_budget_exhausted")
    status, attempts, err, lease, next_at, resume, _ = world.round()
    assert (status, attempts, err, lease, resume) == (
        "waiting_budget",
        0,
        "daily_budget_exhausted",
        None,
        "clustering",
    )
    assert next_at is not None
    # Not before its time...
    assert (await pipeline(pool).tick(only_round=world.round_id)).outcome == "idle"
    # ...then it picks up where it stopped.
    world.sql("update public.rounds set next_attempt_at = now() where id = %s", (world.round_id,))
    report = await pipeline(pool).tick(only_round=world.round_id)
    assert (report.step, report.status) == ("clustering", "scripting")


async def test_errors_back_off_then_fail_after_max_attempts(
    pool: AsyncConnectionPool, world: World
) -> None:
    class Down:
        async def embed(self, **_: Any) -> Any:
            raise RuntimeError("provider down")

    world.idea("The robot dances")
    world.close()
    p = pipeline(pool)
    await p.tick(only_round=world.round_id)
    await p.tick(only_round=world.round_id)
    r = ModelRouter.load()
    down = AI(
        r, BudgetGuard(FakeLedger(), r), dataclasses.replace(fake_adapters(), embedder=Down())
    )
    report = await pipeline(pool, down).tick(only_round=world.round_id)
    assert (report.outcome, report.status) == ("retry", "clustering")
    _, attempts, err, _, next_at, _, _ = world.round()
    assert attempts == 1 and "provider down" in err and next_at is not None
    for _ in range(4):
        world.sql(
            "update public.rounds set next_attempt_at = null where id = %s", (world.round_id,)
        )
        report = await pipeline(pool, down).tick(only_round=world.round_id)
    assert (report.outcome, report.status) == ("failed", "failed")
    assert world.round()[:2] == ("failed", 5)


async def test_a_claimed_round_is_not_claimed_twice(
    pool: AsyncConnectionPool, world: World
) -> None:
    world.idea("The robot dances")
    world.close()
    store = PgPipeline(pool)
    await store.close_due(world.round_id)
    first = await store.claim(world.round_id)
    assert first is not None and first.status == "closed"
    assert await store.claim(world.round_id) is None  # leased
    # A worker that lost its lease can't move the round.
    stale = dataclasses.replace(first, lease_id=uuid.uuid4())
    assert await store.advance(stale, "reviewing") is False
    assert await store.advance(first, "reviewing") is True


async def test_the_kill_switch_setting_stops_the_tick(
    pool: AsyncConnectionPool, world: World
) -> None:
    world.close()
    report = await pipeline(pool, tick_enabled=False).tick(only_round=world.round_id)
    assert report.outcome == "disabled" and world.round()[0] == "open"


async def test_my_idea_reports_its_group_rank(pool: AsyncConnectionPool, world: World) -> None:
    a = world.idea("The robot finds a secret door")
    world.idea("The robot opens the secret door")
    world.close()
    await run_until_stuck(pipeline(pool), world)
    [(user,)] = world.sql("select user_id from public.submissions where id = %s", (a,))
    mine = await PgSubmissions(pool).get_mine(world.round_id, user)
    assert mine.record is not None and mine.record.cluster_rank == 1
