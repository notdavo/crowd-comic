import asyncio
import hashlib
import hmac
import logging
import uuid
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from crowdcomic.ai.router import ModelRouter
from crowdcomic.api.deps import (
    CurrentUser,
    get_budget_ledger,
    get_pool,
    get_router,
    get_settings_reader,
    get_submission_repo,
    get_user_repo,
)
from crowdcomic.api.schemas import (
    Health,
    IdeaIn,
    Me,
    MeUpdate,
    PublicConfig,
    ServerTime,
    Submission,
)
from crowdcomic.budget.guard import ai_status
from crowdcomic.budget.ledger import BudgetLedger
from crowdcomic.db.app_settings import SettingsReader
from crowdcomic.db.submissions import SubmissionRecord, SubmissionRepo, SubmitError
from crowdcomic.db.users import UserRecord, UserRepo
from crowdcomic.ideas import IdeaRejected, clean_idea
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
    ledger: Annotated[BudgetLedger, Depends(get_budget_ledger)],
    models: Annotated[ModelRouter, Depends(get_router)],
) -> PublicConfig:
    try:
        values = await reader.get_many(PUBLIC_KEYS)
        state = await ledger.state()
    except (PoolTimeout, psycopg.Error) as exc:
        log.warning("config read failed", extra={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    missing = [k for k in PUBLIC_KEYS if k not in values]
    if missing:
        log.error("app_settings missing keys", extra={"missing": missing})
        raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "settings incomplete")
    return PublicConfig.model_validate(
        values | {"ai_status": ai_status(state, models.largest_step_estimate())}
    )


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


# --- Ideas (V5, #73) ------------------------------------------------------------------------------

_SUBMIT_ERRORS: dict[str, tuple[int, str]] = {
    "round_not_found": (status.HTTP_404_NOT_FOUND, "That round doesn't exist."),
    "round_closed": (status.HTTP_409_CONFLICT, "This round is closed. Ideas are no longer taken."),
    "already_submitted": (
        status.HTTP_409_CONFLICT,
        "You've already sent your idea for this round. Come back for the next page!",
    ),
    "duplicate": (
        status.HTTP_409_CONFLICT,
        "Someone already sent exactly this idea. Put it in your own words: similar ideas are "
        "counted together.",
    ),
}


def _error(code: int, kind: str, message: str) -> HTTPException:
    return HTTPException(code, {"code": kind, "message": message})


def _submission(rec: SubmissionRecord) -> Submission:
    return Submission(
        id=rec.id,
        round_id=rec.round_id,
        body=rec.body,
        status=rec.status,
        created_at=rec.created_at,
    )


def ip_hash(request: Request) -> str | None:
    """A keyed hash of the client IP (uvicorn's --proxy-headers resolves it), never the raw IP."""
    settings: Settings = request.app.state.settings
    host = request.client.host if request.client else None
    if settings.ip_hash_salt is None or not host:
        return None
    key = settings.ip_hash_salt.get_secret_value().encode()
    return hmac.new(key, host.encode(), hashlib.sha256).hexdigest()


@router.post(
    "/api/rounds/{round_id}/submissions",
    tags=["ideas"],
    status_code=status.HTTP_201_CREATED,
    responses={404: {}, 409: {}, 422: {}, 503: {}},
)
async def submit_idea(
    round_id: uuid.UUID,
    idea_in: IdeaIn,
    user: CurrentUser,
    request: Request,
    response: Response,
    reader: Annotated[SettingsReader, Depends(get_settings_reader)],
    repo: Annotated[SubmissionRepo, Depends(get_submission_repo)],
) -> Submission:
    """Send the signed-in user's one idea for an open round. A second one is a 409."""
    response.headers["Cache-Control"] = "private, no-store"
    try:
        max_chars = int((await reader.get_many(["max_idea_chars"]))["max_idea_chars"])
    except (PoolTimeout, psycopg.Error, KeyError, TypeError, ValueError) as exc:
        log.warning("max_idea_chars unavailable", extra={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "settings unavailable") from exc
    try:
        idea = clean_idea(idea_in.body, max_chars)
    except IdeaRejected as exc:
        raise _error(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.code, exc.message) from exc
    try:
        rec = await repo.create(round_id, user.id, idea, ip_hash(request))
    except SubmitError as exc:
        code, message = _SUBMIT_ERRORS[exc.code]
        raise _error(code, exc.code, message) from exc
    except (PoolTimeout, psycopg.Error) as exc:
        log.warning("submission insert failed", extra={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    log.info("idea submitted", extra={"round_id": str(round_id), "submission_id": str(rec.id)})
    return _submission(rec)


@router.get("/api/rounds/{round_id}/submissions/me", tags=["ideas"])
async def my_idea(
    round_id: uuid.UUID,
    user: CurrentUser,
    response: Response,
    repo: Annotated[SubmissionRepo, Depends(get_submission_repo)],
) -> Submission | None:
    """The signed-in user's idea for the round, or null if they haven't sent one."""
    response.headers["Cache-Control"] = "private, no-store"
    try:
        rec = await repo.get_mine(round_id, user.id)
    except (PoolTimeout, psycopg.Error) as exc:
        log.warning("submission read failed", extra={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    return _submission(rec) if rec else None
