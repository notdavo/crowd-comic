"""Verify Supabase access tokens (asymmetric JWTs) against the project's JWKS.

Supabase signs session tokens with an asymmetric key (ES256 on our projects) and publishes the
public keys at `{SUPABASE_URL}/auth/v1/.well-known/jwks.json`. We fetch them with httpx, cache
them, and refetch (rate-limited) when a token names a key id we have not seen, which is what
happens after a key rotation. No shared JWT secret lives on the server.
"""

import asyncio
import logging
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx
import jwt

log = logging.getLogger(__name__)

ALGORITHMS = ["ES256", "RS256"]  # asymmetric only: never accept HS256 or "none"
AUDIENCE = "authenticated"
JWKS_TTL_S = 600
JWKS_MIN_REFRESH_S = 30
LEEWAY_S = 30


class InvalidToken(Exception):
    """The bearer token is missing, malformed, expired or not signed by our project."""


class JwksUnavailable(Exception):
    """The JWKS endpoint could not be reached: a server-side problem, not the caller's fault."""


@dataclass(frozen=True)
class TokenClaims:
    user_id: uuid.UUID
    session_id: str | None


class JwksCache:
    def __init__(self, url: str, client: httpx.AsyncClient | None = None) -> None:
        self._url = url
        self._client = client
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched_at = float("-inf")
        self._lock = asyncio.Lock()

    async def _fetch(self) -> None:
        try:
            if self._client is not None:
                res = await self._client.get(self._url, timeout=5)
            else:
                async with httpx.AsyncClient() as client:
                    res = await client.get(self._url, timeout=5)
            res.raise_for_status()
            data = res.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise JwksUnavailable(type(exc).__name__) from exc
        keys: dict[str, jwt.PyJWK] = {}
        for raw in data.get("keys", []):
            try:
                key = jwt.PyJWK(raw)
            except jwt.PyJWTError:
                continue  # unsupported key type: skip it rather than fail them all
            if raw.get("kid") and key.algorithm_name in ALGORITHMS:
                keys[raw["kid"]] = key
        self._keys = keys
        self._fetched_at = time.monotonic()
        log.info("jwks refreshed", extra={"keys": len(keys)})

    async def get(self, kid: str) -> jwt.PyJWK:
        age = time.monotonic() - self._fetched_at
        if kid in self._keys and age < JWKS_TTL_S:
            return self._keys[kid]
        async with self._lock:
            age = time.monotonic() - self._fetched_at
            stale = age >= JWKS_TTL_S
            unknown_and_may_refresh = kid not in self._keys and age >= JWKS_MIN_REFRESH_S
            if stale or unknown_and_may_refresh:
                try:
                    await self._fetch()
                except JwksUnavailable:
                    if kid not in self._keys:
                        raise
                    log.warning("jwks refresh failed; using cached keys")
        if kid not in self._keys:
            raise InvalidToken("unknown signing key")
        return self._keys[kid]


class TokenVerifier:
    def __init__(self, supabase_url: str, client: httpx.AsyncClient | None = None) -> None:
        base = supabase_url.rstrip("/")
        self.issuer = f"{base}/auth/v1"
        self.jwks = JwksCache(f"{self.issuer}/.well-known/jwks.json", client)

    async def verify(self, token: str) -> TokenClaims:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            raise InvalidToken("malformed token") from exc
        kid = header.get("kid")
        if not isinstance(kid, str) or header.get("alg") not in ALGORITHMS:
            raise InvalidToken("unsupported token")
        key = await self.jwks.get(kid)
        try:
            claims: dict[str, Any] = jwt.decode(
                token,
                key,
                algorithms=ALGORITHMS,
                audience=AUDIENCE,
                issuer=self.issuer,
                leeway=LEEWAY_S,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
        except jwt.PyJWTError as exc:
            raise InvalidToken(type(exc).__name__) from exc
        if claims.get("role") != "authenticated" or claims.get("is_anonymous") is True:
            raise InvalidToken("not a signed-in user")
        try:
            user_id = uuid.UUID(str(claims["sub"]))
        except ValueError as exc:
            raise InvalidToken("bad subject") from exc
        sid = claims.get("session_id")
        return TokenClaims(user_id=user_id, session_id=sid if isinstance(sid, str) else None)
