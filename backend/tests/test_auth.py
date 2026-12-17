"""JWT verification against a JWKS, and the /api/me + admin dependencies (V4, #72). No network:
the JWKS is served by an httpx MockTransport and the user repo is a fake."""

import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import httpx
import jwt
import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from crowdcomic.api.deps import AdminUser, get_user_repo
from crowdcomic.auth import InvalidToken, JwksUnavailable, TokenVerifier
from crowdcomic.db.users import UserRecord
from crowdcomic.main import create_app
from tests.conftest import make_settings

SUPABASE = "https://proj.supabase.test"
ISSUER = f"{SUPABASE}/auth/v1"
USER_ID = uuid.UUID("11111111-2222-3333-4444-555555555555")


class Signer:
    """An ES256 key pair plus the JWKS document that publishes its public half."""

    def __init__(self, kid: str = "kid-1") -> None:
        self.kid = kid
        self.key = ec.generate_private_key(ec.SECP256R1())
        jwk: dict[str, Any] = jwt.algorithms.ECAlgorithm.to_jwk(self.key.public_key(), as_dict=True)
        self.jwk = jwk | {"kid": kid, "alg": "ES256", "use": "sig"}

    def token(self, **overrides: Any) -> str:
        now = int(time.time())
        claims: dict[str, Any] = {
            "sub": str(USER_ID),
            "aud": "authenticated",
            "iss": ISSUER,
            "role": "authenticated",
            "iat": now,
            "exp": now + 3600,
            "session_id": "sess-1",
            "is_anonymous": False,
        }
        claims |= overrides
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, self.key, algorithm="ES256", headers={"kid": self.kid})


class JwksServer:
    def __init__(self, *signers: Signer) -> None:
        self.keys = [s.jwk for s in signers]
        self.calls = 0
        self.fail = False

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.calls += 1
        assert str(request.url) == f"{ISSUER}/.well-known/jwks.json"
        if self.fail:
            return httpx.Response(500)
        return httpx.Response(200, json={"keys": self.keys})

    def verifier(self) -> TokenVerifier:
        return TokenVerifier(
            SUPABASE, httpx.AsyncClient(transport=httpx.MockTransport(self.handler))
        )


@pytest.fixture
def signer() -> Signer:
    return Signer()


@pytest.fixture
def jwks(signer: Signer) -> JwksServer:
    return JwksServer(signer)


# --- TokenVerifier -------------------------------------------------------------------------------


async def test_valid_token(signer: Signer, jwks: JwksServer) -> None:
    claims = await jwks.verifier().verify(signer.token())
    assert claims.user_id == USER_ID
    assert claims.session_id == "sess-1"


@pytest.mark.parametrize(
    "overrides",
    [
        {"exp": int(time.time()) - 120},  # expired (beyond the 30 s leeway)
        {"aud": "anon"},
        {"iss": "https://other.supabase.test/auth/v1"},
        {"role": "anon"},
        {"is_anonymous": True},
        {"sub": "not-a-uuid"},
        {"exp": None},
        {"sub": None},
    ],
)
async def test_bad_claims_rejected(
    signer: Signer, jwks: JwksServer, overrides: dict[str, Any]
) -> None:
    with pytest.raises(InvalidToken):
        await jwks.verifier().verify(signer.token(**overrides))


async def test_signature_from_another_key_rejected(signer: Signer, jwks: JwksServer) -> None:
    forger = Signer(kid=signer.kid)  # same kid, different key
    with pytest.raises(InvalidToken):
        await jwks.verifier().verify(forger.token())


async def test_hs256_and_none_rejected(jwks: JwksServer) -> None:
    hs = jwt.encode(
        {"sub": str(USER_ID)}, "secret-" * 8, algorithm="HS256", headers={"kid": "kid-1"}
    )
    unsigned = jwt.encode({"sub": str(USER_ID)}, None, algorithm="none", headers={"kid": "kid-1"})
    for token in (hs, unsigned, "garbage", ""):
        with pytest.raises(InvalidToken):
            await jwks.verifier().verify(token)


async def test_jwks_is_cached(signer: Signer, jwks: JwksServer) -> None:
    v = jwks.verifier()
    for _ in range(3):
        await v.verify(signer.token())
    assert jwks.calls == 1


async def test_unknown_kid_refetches_at_most_every_30s(signer: Signer, jwks: JwksServer) -> None:
    v = jwks.verifier()
    await v.verify(signer.token())
    rotated = Signer(kid="kid-2")
    jwks.keys.append(rotated.jwk)
    with pytest.raises(InvalidToken):  # too soon after the last fetch: no refetch
        await v.verify(rotated.token())
    assert jwks.calls == 1
    v.jwks._fetched_at -= 31
    assert (await v.verify(rotated.token())).user_id == USER_ID
    assert jwks.calls == 2


async def test_jwks_down(signer: Signer, jwks: JwksServer) -> None:
    jwks.fail = True
    with pytest.raises(JwksUnavailable):
        await jwks.verifier().verify(signer.token())


async def test_stale_keys_still_used_when_refresh_fails(signer: Signer, jwks: JwksServer) -> None:
    v = jwks.verifier()
    await v.verify(signer.token())
    v.jwks._fetched_at -= 10_000
    jwks.fail = True
    assert (await v.verify(signer.token())).user_id == USER_ID


# --- /api/me and the dependencies ----------------------------------------------------------------


def user(**overrides: Any) -> UserRecord:
    base = UserRecord(
        id=USER_ID,
        email="reader@example.com",
        display_name="Reader",
        role="user",
        is_banned=False,
        confirmed=True,
        created_at=datetime(2026, 12, 16, tzinfo=UTC),
    )
    return replace(base, **overrides)


class FakeUsers:
    def __init__(self, record: UserRecord | None) -> None:
        self.record = record
        self.error: Exception | None = None

    async def get(self, user_id: uuid.UUID) -> UserRecord | None:
        if self.error:
            raise self.error
        return self.record if self.record and self.record.id == user_id else None

    async def set_display_name(self, user_id: uuid.UUID, name: str) -> UserRecord | None:
        if self.record is None or self.record.id != user_id:
            return None
        self.record = replace(self.record, display_name=name)
        return self.record


@pytest.fixture
def users() -> FakeUsers:
    return FakeUsers(user())


@pytest.fixture
def auth_app(jwks: JwksServer, users: FakeUsers) -> FastAPI:
    app = create_app(make_settings(supabase_url=SUPABASE))
    app.state.verifier = jwks.verifier()
    app.dependency_overrides[get_user_repo] = lambda: users

    @app.get("/test/admin")
    async def admin_only(admin: AdminUser) -> dict[str, str]:
        return {"ok": admin.role}

    return app


@pytest.fixture
async def api(auth_app: FastAPI) -> AsyncIterator[AsyncClient]:
    async with AsyncClient(transport=ASGITransport(app=auth_app), base_url="http://test") as c:
        yield c


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def test_me_returns_profile(api: AsyncClient, signer: Signer) -> None:
    res = await api.get("/api/me", headers=bearer(signer.token()))
    assert res.status_code == 200
    assert res.json() == {
        "id": str(USER_ID),
        "email": "reader@example.com",
        "display_name": "Reader",
        "role": "user",
        "created_at": "2026-12-16T00:00:00Z",
    }
    assert res.headers["cache-control"] == "private, no-store"


async def test_me_without_token_is_401(api: AsyncClient) -> None:
    res = await api.get("/api/me")
    assert res.status_code == 401
    assert res.headers["www-authenticate"] == "Bearer"


async def test_me_with_bad_token_is_401(api: AsyncClient, signer: Signer) -> None:
    res = await api.get("/api/me", headers=bearer(signer.token(aud="nope")))
    assert res.status_code == 401


async def test_unknown_user_is_401(api: AsyncClient, signer: Signer, users: FakeUsers) -> None:
    users.record = None
    res = await api.get("/api/me", headers=bearer(signer.token()))
    assert res.status_code == 401


@pytest.mark.parametrize(
    ("record", "detail"),
    [(user(confirmed=False), "email not confirmed"), (user(is_banned=True), "account suspended")],
)
async def test_unconfirmed_or_banned_is_403(
    api: AsyncClient, signer: Signer, users: FakeUsers, record: UserRecord, detail: str
) -> None:
    users.record = record
    res = await api.get("/api/me", headers=bearer(signer.token()))
    assert res.status_code == 403
    assert res.json()["detail"] == detail


async def test_db_down_is_503(api: AsyncClient, signer: Signer, users: FakeUsers) -> None:
    users.error = psycopg.OperationalError("down")
    res = await api.get("/api/me", headers=bearer(signer.token()))
    assert res.status_code == 503


async def test_jwks_down_is_503(api: AsyncClient, signer: Signer, jwks: JwksServer) -> None:
    jwks.fail = True
    res = await api.get("/api/me", headers=bearer(signer.token()))
    assert res.status_code == 503


async def test_auth_not_configured_is_503(client: AsyncClient) -> None:
    res = await client.get("/api/me", headers=bearer("x.y.z"))
    assert res.status_code == 503


async def test_admin_dependency(api: AsyncClient, signer: Signer, users: FakeUsers) -> None:
    assert (await api.get("/test/admin", headers=bearer(signer.token()))).status_code == 403
    users.record = user(role="admin")
    res = await api.get("/test/admin", headers=bearer(signer.token()))
    assert res.status_code == 200
    assert res.json() == {"ok": "admin"}


async def test_update_display_name(api: AsyncClient, signer: Signer, users: FakeUsers) -> None:
    res = await api.patch(
        "/api/me", headers=bearer(signer.token()), json={"display_name": "  Ink Fox "}
    )
    assert res.status_code == 200
    assert res.json()["display_name"] == "Ink Fox"
    assert users.record is not None and users.record.display_name == "Ink Fox"


@pytest.mark.parametrize("name", ["x", "y" * 33, "bad\nname", "   "])
async def test_update_display_name_validates(api: AsyncClient, signer: Signer, name: str) -> None:
    res = await api.patch("/api/me", headers=bearer(signer.token()), json={"display_name": name})
    assert res.status_code == 422


async def test_update_requires_sign_in(api: AsyncClient) -> None:
    res = await api.patch("/api/me", json={"display_name": "Ink Fox"})
    assert res.status_code == 401
