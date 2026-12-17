"""Schema + RLS tests for comics/pages/panels/profiles (V1, #69). Needs a real Postgres with
the migrations applied (dev project or CI). Every test runs in a rolled-back transaction, so
nothing is left behind, and uses its own slugs so existing seeded data doesn't interfere."""

import dataclasses
import json
import uuid

import psycopg
import pytest

from crowdcomic.seed.content import first_comic
from crowdcomic.seed.run import SeedResult, upsert

pytestmark = pytest.mark.integration


def seed_as(conn: psycopg.Connection, slug: str, status: str = "active") -> SeedResult:
    res = upsert(conn, dataclasses.replace(first_comic(), slug=slug))
    conn.execute("update public.comics set status = %s where id = %s", (status, res.comic_id))
    return res


def as_role(conn: psycopg.Connection, role: str, sub: uuid.UUID | None = None) -> None:
    claims = {"role": role, "sub": str(sub)} if sub else {"role": role}
    conn.execute("select set_config('request.jwt.claims', %s, true)", (json.dumps(claims),))
    conn.execute(f"set local role {role}")


def slug() -> str:
    return f"test-{uuid.uuid4().hex[:12]}"


def test_seed_is_idempotent(conn: psycopg.Connection) -> None:
    s = slug()
    first, second = seed_as(conn, s), seed_as(conn, s)
    assert first == second
    counts = conn.execute(
        """select (select count(*) from public.characters where comic_id = %(c)s),
                  (select count(*) from public.pages where comic_id = %(c)s),
                  (select count(*) from public.panels where page_id = %(p)s)""",
        {"c": first.comic_id, "p": first.page_id},
    ).fetchone()
    assert counts == (2, 1, 3)


def test_seed_keeps_existing_comic_status(conn: psycopg.Connection) -> None:
    s = slug()
    res = seed_as(conn, s, status="paused")
    upsert(conn, dataclasses.replace(first_comic(), slug=s))
    row = conn.execute("select status from public.comics where id = %s", (res.comic_id,))
    assert row.fetchone() == ("paused",)


def test_duplicate_page_number_rejected(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    with pytest.raises(psycopg.errors.UniqueViolation):
        conn.execute(
            "insert into public.pages (comic_id, page_number, summary) values (%s, 1, 'dup')",
            (res.comic_id,),
        )


def test_published_page_needs_published_at(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "insert into public.pages (comic_id, page_number, summary, is_published)"
            " values (%s, 2, 's', true)",
            (res.comic_id,),
        )


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_clients_read_only_published_pages_of_visible_comics(
    conn: psycopg.Connection, role: str
) -> None:
    active, done, draft, paused = (
        seed_as(conn, slug(), st) for st in ("active", "completed", "draft", "paused")
    )
    hidden_page = conn.execute(
        "insert into public.pages (comic_id, page_number, summary) values (%s, 2, 'wip')"
        " returning id",
        (active.comic_id,),
    ).fetchone()
    assert hidden_page is not None
    conn.execute(
        "insert into public.panels (page_id, panel_index, image_path, width, height, alt_text)"
        " values (%s, 1, 'x.png', 1, 1, 'wip')",
        (hidden_page[0],),
    )
    ours = [active.comic_id, done.comic_id, draft.comic_id, paused.comic_id]

    as_role(conn, role)
    comics = {
        r[0]
        for r in conn.execute("select id from public.comics where id = any(%s)", (ours,)).fetchall()
    }
    assert comics == {active.comic_id, done.comic_id}

    pages = {
        r[0]
        for r in conn.execute(
            "select id from public.pages where comic_id = any(%s)", (ours,)
        ).fetchall()
    }
    assert pages == {active.page_id, done.page_id}

    panels = conn.execute(
        "select p.page_id, count(*) from public.panels p"
        " join public.pages pg on pg.id = p.page_id where pg.comic_id = any(%s)"
        " group by p.page_id",
        (ours,),
    ).fetchall()
    assert dict(panels) == {active.page_id: 3, done.page_id: 3}


def test_anon_reads_summaries_of_published_pages_only(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    add_page(conn, res.comic_id, 2, published=False)
    as_role(conn, "anon")
    rows = conn.execute(
        "select page_number, summary from public.pages where comic_id = %s order by 1",
        (res.comic_id,),
    ).fetchall()
    assert [n for n, _ in rows] == [1]
    assert rows[0][1].startswith("Mia's broken radio")


@pytest.mark.parametrize(
    "sql",
    [
        "select story_bible from public.comics",
        "select style_guide from public.comics",
        "select budget_usd from public.comics",
        "select * from public.comics",
        "select id from public.characters",
        "select id from public.profiles",
    ],
)
def test_anon_cannot_read_internal_columns(conn: psycopg.Connection, sql: str) -> None:
    as_role(conn, "anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(sql)


@pytest.mark.parametrize("role", ["anon", "authenticated"])
@pytest.mark.parametrize(
    "sql",
    [
        "insert into public.comics (slug, title, premise, style_guide) values ('x','x','x','x')",
        "update public.comics set title = 'pwned'",
        "update public.panels set alt_text = 'pwned'",
        "delete from public.pages",
    ],
)
def test_clients_cannot_write_comics(conn: psycopg.Connection, role: str, sql: str) -> None:
    as_role(conn, role)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(sql)


def new_user(conn: psycopg.Connection) -> uuid.UUID:
    uid = uuid.uuid4()
    conn.execute(
        "insert into auth.users (id, aud, role, email) values (%s, 'authenticated',"
        " 'authenticated', %s)",
        (uid, f"{uid.hex}@example.test"),
    )
    return uid


def test_profile_created_on_signup_and_private(conn: psycopg.Connection) -> None:
    me, other = new_user(conn), new_user(conn)
    assert conn.execute("select role from public.profiles where id = %s", (me,)).fetchone() == (
        "user",
    )

    as_role(conn, "authenticated", me)
    visible = {
        r[0]
        for r in conn.execute(
            "select id from public.profiles where id = any(%s)", ([me, other],)
        ).fetchall()
    }
    assert visible == {me}

    conn.execute(
        "update public.profiles set display_name = 'Neo' where id = any(%s)", ([me, other],)
    )
    conn.execute("reset role")
    names = dict(
        conn.execute(
            "select id, display_name from public.profiles where id = any(%s)", ([me, other],)
        ).fetchall()
    )
    assert names == {me: "Neo", other: None}


@pytest.mark.parametrize("column", ["role", "is_banned"])
def test_user_cannot_escalate_own_profile(conn: psycopg.Connection, column: str) -> None:
    me = new_user(conn)
    as_role(conn, "authenticated", me)
    value = "'admin'" if column == "role" else "true"
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(f"update public.profiles set {column} = {value} where id = %s", (me,))  # noqa: S608 (fixed test values)


# --- V2 (#70): page history + deep links ---------------------------------------------------


def add_page(conn: psycopg.Connection, comic_id: uuid.UUID, n: int, published: bool) -> uuid.UUID:
    row = conn.execute(
        "insert into public.pages (comic_id, page_number, summary, is_published, published_at)"
        " values (%s, %s, 's', %s, case when %s then now() end) returning id",
        (comic_id, n, published, published),
    ).fetchone()
    assert row is not None
    return row[0]


@pytest.mark.parametrize("role", ["anon", "authenticated"])
def test_page_index_lists_only_published_pages_in_order(
    conn: psycopg.Connection, role: str
) -> None:
    res = seed_as(conn, slug())
    add_page(conn, res.comic_id, 3, published=True)
    add_page(conn, res.comic_id, 2, published=True)
    add_page(conn, res.comic_id, 4, published=False)  # being drawn right now

    as_role(conn, role)
    # The reader's thumbnail-index query (frontend/src/comic/api.ts fetchPageIndex).
    numbers = [
        r[0]
        for r in conn.execute(
            "select page_number from public.pages where comic_id = %s and is_published"
            " order by page_number",
            (res.comic_id,),
        ).fetchall()
    ]
    assert numbers == [1, 2, 3]
    # A deep link to the unpublished page finds nothing, even without the is_published filter.
    hidden = conn.execute(
        "select id from public.pages where comic_id = %s and page_number = 4", (res.comic_id,)
    ).fetchall()
    assert hidden == []


def test_published_pages_index_exists(conn: psycopg.Connection) -> None:
    row = conn.execute(
        "select indexdef from pg_indexes"
        " where schemaname = 'public' and indexname = 'pages_published_by_number'"
    ).fetchone()
    assert row is not None
    assert "(comic_id, page_number)" in row[0]
    assert "WHERE is_published" in row[0]


def test_page_lookup_uses_published_index(conn: psycopg.Connection) -> None:
    res = seed_as(conn, slug())
    conn.execute("set local enable_seqscan = off")  # tiny tables: force the planner's hand
    conn.execute("set local enable_bitmapscan = off")
    plan = "\n".join(
        r[0]
        for r in conn.execute(
            "explain select id from public.pages where comic_id = %s and is_published"
            " order by page_number",
            (res.comic_id,),
        ).fetchall()
    )
    assert "pages_published_by_number" in plan
