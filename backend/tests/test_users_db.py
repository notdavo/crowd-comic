"""Profiles trigger, RLS and the PgUsers repository against a real Postgres (V4, #72). Each test
inserts its own auth.users row inside a rolled-back transaction, so nothing is left behind."""

import json
import uuid
from collections.abc import AsyncIterator
from typing import Any

import psycopg
import pytest
from psycopg_pool import AsyncConnectionPool

from crowdcomic.db.users import PgUsers
from tests.test_comics_db import as_role

pytestmark = pytest.mark.integration


def add_auth_user(
    conn: psycopg.Connection, meta: dict[str, Any] | None = None, confirmed: bool = True
) -> uuid.UUID:
    uid = uuid.uuid4()
    conn.execute(
        """insert into auth.users (id, aud, role, email, raw_user_meta_data, email_confirmed_at)
           values (%s, 'authenticated', 'authenticated', %s, %s, case when %s then now() end)""",
        (uid, f"{uid.hex[:12]}@example.test", json.dumps(meta or {}), confirmed),
    )
    return uid


def profile(conn: psycopg.Connection, uid: uuid.UUID) -> tuple[Any, ...] | None:
    return conn.execute(
        "select display_name, role::text, is_banned from public.profiles where id = %s", (uid,)
    ).fetchone()


def test_sign_up_creates_profile(conn: psycopg.Connection) -> None:
    uid = add_auth_user(conn)
    assert profile(conn, uid) == (None, "user", False)


@pytest.mark.parametrize(
    ("given", "stored"),
    [
        ("  Ink Fox  ", "Ink Fox"),
        ("x", None),
        ("y" * 33, None),
        ("bad\nname", None),
        (123, "123"),  # ->> turns a JSON number into text
    ],
)
def test_sign_up_display_name_is_cleaned(
    conn: psycopg.Connection, given: object, stored: str | None
) -> None:
    uid = add_auth_user(conn, {"display_name": given})
    assert profile(conn, uid) == (stored, "user", False)


@pytest.mark.parametrize(
    ("meta", "stored"),
    [
        ({"full_name": "Ana Ink", "name": "Ana I."}, "Ana Ink"),  # Google: full_name first
        ({"name": "  Ana  "}, "Ana"),
        ({"full_name": "A" * 40}, "A" * 32),  # long Google names are cut, not dropped
        ({"full_name": "bad\tname", "name": "Ana"}, "Ana"),
        ({"display_name": "Typed", "full_name": "Google Name"}, "Typed"),
        ({"display_name": "x", "full_name": "Google Name"}, "Google Name"),
        ({"full_name": "x"}, None),
    ],
)
def test_sign_up_display_name_from_google(
    conn: psycopg.Connection, meta: dict[str, Any], stored: str | None
) -> None:
    uid = add_auth_user(conn, meta)
    assert profile(conn, uid) == (stored, "user", False)


def test_profile_rls_own_row_only(conn: psycopg.Connection) -> None:
    me, other = add_auth_user(conn), add_auth_user(conn)
    as_role(conn, "authenticated", me)
    rows = conn.execute("select id from public.profiles").fetchall()
    assert rows == [(me,)]
    conn.execute("update public.profiles set display_name = 'Mine' where id = %s", (me,))
    cur = conn.execute("update public.profiles set display_name = 'Hijack' where id = %s", (other,))
    assert cur.rowcount == 0
    conn.execute("reset role")
    assert profile(conn, me) == ("Mine", "user", False)
    assert profile(conn, other) == (None, "user", False)


@pytest.mark.parametrize("column", ["role", "is_banned"])
def test_users_cannot_promote_or_unban_themselves(conn: psycopg.Connection, column: str) -> None:
    me = add_auth_user(conn)
    as_role(conn, "authenticated", me)
    value = "'admin'" if column == "role" else "false"
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(f"update public.profiles set {column} = {value} where id = %s", (me,))  # noqa: S608


def test_anon_cannot_read_profiles(conn: psycopg.Connection) -> None:
    add_auth_user(conn)
    as_role(conn, "anon")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("select * from public.profiles")


def test_control_characters_rejected_by_db(conn: psycopg.Connection) -> None:
    me = add_auth_user(conn)
    with pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("update public.profiles set display_name = e'a\\tb' where id = %s", (me,))


# --- PgUsers (async, through a pool). Commits are unavoidable here, so clean up afterwards. -------


@pytest.fixture
async def pool(database_url: str) -> AsyncIterator[AsyncConnectionPool]:
    async with AsyncConnectionPool(
        database_url, min_size=1, max_size=2, kwargs={"autocommit": True}
    ) as p:
        yield p


@pytest.fixture
def committed_user(database_url: str) -> Any:
    created: list[uuid.UUID] = []

    def make(confirmed: bool = True) -> uuid.UUID:
        with psycopg.connect(database_url, autocommit=True) as c:
            uid = add_auth_user(c, {"display_name": "Pool Test"}, confirmed)
        created.append(uid)
        return uid

    yield make
    with psycopg.connect(database_url, autocommit=True) as c:
        c.execute("delete from auth.users where id = any(%s)", (created,))


async def test_pg_users_get_and_update(pool: AsyncConnectionPool, committed_user: Any) -> None:
    repo = PgUsers(pool)
    uid = committed_user()
    rec = await repo.get(uid)
    assert rec is not None
    assert (rec.display_name, rec.role, rec.is_banned, rec.confirmed) == (
        "Pool Test",
        "user",
        False,
        True,
    )
    assert rec.email and rec.email.endswith("@example.test")
    updated = await repo.set_display_name(uid, "Renamed")
    assert updated is not None and updated.display_name == "Renamed"
    assert await repo.get(uuid.uuid4()) is None


async def test_pg_users_unconfirmed(pool: AsyncConnectionPool, committed_user: Any) -> None:
    rec = await PgUsers(pool).get(committed_user(confirmed=False))
    assert rec is not None and rec.confirmed is False


async def test_pg_users_google_sign_in(pool: AsyncConnectionPool, database_url: str) -> None:
    """A Google sign-in arrives confirmed, with Google's name and no display_name (V4G, #100)."""
    uid = uuid.uuid4()
    with psycopg.connect(database_url, autocommit=True) as c:
        c.execute(
            """insert into auth.users (id, aud, role, email, raw_app_meta_data,
                                       raw_user_meta_data, email_confirmed_at)
               values (%s, 'authenticated', 'authenticated', %s, %s, %s, now())""",
            (
                uid,
                f"{uid.hex[:12]}@example.test",
                json.dumps({"provider": "google", "providers": ["google"]}),
                json.dumps({"full_name": "Ana Ink", "name": "Ana Ink", "email_verified": True}),
            ),
        )
    try:
        rec = await PgUsers(pool).get(uid)
        assert rec is not None
        assert (rec.display_name, rec.confirmed, rec.is_banned) == ("Ana Ink", True, False)
    finally:
        with psycopg.connect(database_url, autocommit=True) as c:
            c.execute("delete from auth.users where id = %s", (uid,))
