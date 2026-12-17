import asyncio
import logging
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from crowdcomic.api.deps import CurrentUser, get_pool, get_settings_reader, get_user_repo
from crowdcomic.api.schemas import Health, Me, MeUpdate, PublicConfig, ServerTime
from crowdcomic.db.app_settings import SettingsReader
from crowdcomic.db.users import UserRecord, UserRepo
from crowdcomic.settings import Settings

log = logging.getLogger(__name__)
router = APIRouter()

PUBLIC_KEYS = ("max_idea_chars",)


async def _ping(pool: AsyncConnectionPool) -> bool:
    try:
        async with asyncio.timeout(2):
            async with pool.connection() as conn:
                await conn.execute("select 1")
        return True
    except (TimeoutError, PoolTimeout, psycopg.Error) as exc:
        log.warning("db ping failed", extra={"error": type(exc).__name__})
        return False


@router.get("/health", tags=["ops"])
async def health(
    request: Request, pool: Annotated[AsyncConnectionPool | None, Depends(get_pool)]
) -> Health:
    """Liveness for Render: always 200 while the process is up; `db` reports reachability."""
    settings: Settings = request.app.state.settings
    db: Literal["ok", "unavailable", "not_configured"]
    if pool is None:
        db = "not_configured"
    else:
        db = "ok" if await _ping(pool) else "unavailable"
    return Health(db=db, ai_mode=settings.ai_mode, version=version("crowdcomic"))


@router.get("/api/config", tags=["public"])
async def public_config(
    reader: Annotated[SettingsReader, Depends(get_settings_reader)],
) -> PublicConfig:
    try:
        values = await reader.get_many(PUBLIC_KEYS)
    except (PoolTimeout, psycopg.Error) as exc:
        log.warning("config read failed", extra={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    missing = [k for k in PUBLIC_KEYS if k not in values]
    if missing:
        log.error("app_settings missing keys", extra={"missing": missing})
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "settings incomplete")
    return PublicConfig.model_validate(values)


@router.get("/api/time", tags=["public"])
async def server_time(response: Response) -> ServerTime:
    """Current UTC time for clock-skew correction. No DB: answers even while the DB is down."""
    response.headers["Cache-Control"] = "no-store"
    return ServerTime(now=datetime.now(UTC))


def _me(user: UserRecord) -> Me:
    return Me(
        id=user.id,
        email=user.email,
        display_name=user.display_name,
        role=user.role,
        created_at=user.created_at,
    )


@router.get("/api/me", tags=["account"])
async def get_me(user: CurrentUser, response: Response) -> Me:
    """Who the bearer token belongs to. 401 if not signed in, 403 if unconfirmed or banned."""
    response.headers["Cache-Control"] = "private, no-store"
    return _me(user)


@router.patch("/api/me", tags=["account"])
async def update_me(
    body: MeUpdate,
    user: CurrentUser,
    users: Annotated[UserRepo, Depends(get_user_repo)],
    response: Response,
) -> Me:
    response.headers["Cache-Control"] = "private, no-store"
    try:
        updated = await users.set_display_name(user.id, body.display_name)
    except (PoolTimeout, psycopg.Error) as exc:
        log.warning("profile update failed", extra={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    if updated is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "account not found")
    return _me(updated)
