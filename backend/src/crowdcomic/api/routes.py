import asyncio
import hashlib
import hmac
import logging
import uuid
from dataclasses import asdict
from datetime import UTC, datetime
from importlib.metadata import version
from typing import Annotated, Literal

import psycopg
from fastapi import (
    APIRouter,
    BackgroundTasks,
    Depends,
    Header,
    HTTPException,
    Request,
    Response,
    status,
)
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import AI
from crowdcomic.api.deps import (
    AdminUser,
    CurrentUser,
    get_ai,
    get_budget_ledger,
    get_pipeline,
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
    ModerationRun,
    PublicConfig,
    ServerTime,
    Submission,
    TickAccepted,
    TickRun,
)
from crowdcomic.budget.guard import ai_status
from crowdcomic.budget.ledger import BudgetLedger
from crowdcomic.db.app_settings import SettingsReader
from crowdcomic.db.submissions import (
    MAX_REJECTIONS_PER_ROUND,
    Slot,
    SubmissionRecord,
    SubmissionRepo,
    SubmitError,
    SubmitErrorCode,
)
from crowdcomic.db.users import UserRecord, UserRepo
from crowdcomic.ideas import IdeaRejected, clean_idea
from crowdcomic.moderation.policy import reason_text
from crowdcomic.moderation.service import moderate_idea, moderate_pending
from crowdcomic.pipeline.tick import Pipeline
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
    "no_attempts_left": (
        status.HTTP_409_CONFLICT,
        "You've used all your tries for this round. You can suggest again for the next page.",
    ),
}


def _plural_tries(n: int) -> str:
    return f"{n} {'try' if n == 1 else 'tries'}"


def _rejected_message(reason: str | None, attempts_left: int) -> str:
    text = f"This idea can't be used: {reason_text(reason)}."
    if attempts_left > 0:
        return f"{text} Try a different one ({_plural_tries(attempts_left)} left this round)."
    return f"{text} That was your last try this round. You can suggest again for the next page."


def _error(code: int, kind: str, message: str) -> HTTPException:
    return HTTPException(code, {"code": kind, "message": message})


def _submission(rec: SubmissionRecord, rejections: int) -> Submission:
    return Submission(
        id=rec.id,
        round_id=rec.round_id,
        body=rec.body,
        status=rec.status,
        created_at=rec.created_at,
        reason=reason_text(rec.reason) if rec.status == "rejected" else None,
        attempts_left=max(0, MAX_REJECTIONS_PER_ROUND - rejections),
        cluster_rank=rec.cluster_rank,
    )


def _slot_refusal(slot: Slot) -> SubmitErrorCode | None:
    """Why the idea can't be stored, checked before any AI call is spent on it."""
    if slot.round == "missing":
        return "round_not_found"
    if slot.round == "closed":
        return "round_closed"
    if slot.has_live:
        return "already_submitted"
    if slot.rejections >= MAX_REJECTIONS_PER_ROUND:
        return "no_attempts_left"
    return None


def _db_unavailable(what: str, exc: Exception) -> HTTPException:
    log.warning(what, extra={"error": type(exc).__name__})
    return HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable")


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
    ai: Annotated[AI, Depends(get_ai)],
) -> Submission:
    """Send the signed-in user's one idea for an open round. A second one is a 409.

    Free rules first (422), then the slot checks (no AI call is spent on an idea that can't be
    stored), then moderation: accepted, needs_review (borderline, or AI unavailable: the idea is
    kept and checked later) or rejected (422 `moderation_rejected`, the slot stays free until
    the user's third rejection this round, D6)."""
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
        slot = await repo.slot(round_id, user.id)
    except (PoolTimeout, psycopg.Error) as exc:
        raise _db_unavailable("slot check failed", exc) from exc
    early = _slot_refusal(slot)
    if early is not None:
        code, message = _SUBMIT_ERRORS[early]
        raise _error(code, early, message)

    verdict = await moderate_idea(ai, idea.body, round_id=round_id)
    try:
        rec = await repo.create(round_id, user.id, idea, ip_hash(request), verdict)
    except SubmitError as exc:
        code, message = _SUBMIT_ERRORS[exc.code]
        raise _error(code, exc.code, message) from exc
    except (PoolTimeout, psycopg.Error) as exc:
        raise _db_unavailable("submission insert failed", exc) from exc
    log.info(
        "idea submitted",
        extra={"round_id": str(round_id), "submission_id": str(rec.id), "status": rec.status},
    )
    if rec.status == "rejected":
        left = max(0, MAX_REJECTIONS_PER_ROUND - (slot.rejections + 1))
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            {
                "code": "moderation_rejected",
                "message": _rejected_message(rec.reason, left),
                "attempts_left": left,
            },
        )
    return _submission(rec, slot.rejections)


@router.get("/api/rounds/{round_id}/submissions/me", tags=["ideas"])
async def my_idea(
    round_id: uuid.UUID,
    user: CurrentUser,
    response: Response,
    repo: Annotated[SubmissionRepo, Depends(get_submission_repo)],
) -> Submission | None:
    """The signed-in user's idea for the round (the one in play, else their latest rejected one,
    with its reason), or null if they haven't sent one."""
    response.headers["Cache-Control"] = "private, no-store"
    try:
        mine = await repo.get_mine(round_id, user.id)
    except (PoolTimeout, psycopg.Error) as exc:
        raise _db_unavailable("submission read failed", exc) from exc
    return _submission(mine.record, mine.rejections) if mine.record else None


# --- Moderation (V7, #75) -------------------------------------------------------------------------


@router.post("/api/admin/moderation/pending", tags=["admin"], responses={503: {}})
async def run_pending_moderation(
    admin: AdminUser,
    repo: Annotated[SubmissionRepo, Depends(get_submission_repo)],
    ai: Annotated[AI, Depends(get_ai)],
) -> ModerationRun:
    """Moderate ideas saved while AI was unavailable (the tick's reviewing step does the same).
    Uses only the free moderation model; still budget-guarded and logged."""
    try:
        run = await moderate_pending(ai, repo)
    except (PoolTimeout, psycopg.Error) as exc:
        raise _db_unavailable("pending moderation failed", exc) from exc
    log.info("pending moderation", extra={"admin": str(admin.id), **asdict(run)})
    return ModerationRun(**asdict(run))


# --- Pipeline tick (V9, #77) ----------------------------------------------------------------------


def _tick_lock(request: Request) -> asyncio.Lock:
    lock: asyncio.Lock | None = getattr(request.app.state, "tick_lock", None)
    if lock is None:
        lock = request.app.state.tick_lock = asyncio.Lock()
    return lock


async def _tick_in_background(pipeline: Pipeline, lock: asyncio.Lock) -> None:
    async with lock:
        try:
            await pipeline.tick()
        except Exception:  # logged; the next tick tries again
            log.exception("background tick failed")


@router.post(
    "/internal/tick",
    tags=["ops"],
    status_code=status.HTTP_202_ACCEPTED,
    include_in_schema=False,
    responses={401: {}, 404: {}},
)
async def internal_tick(
    request: Request,
    background: BackgroundTasks,
    pipeline: Annotated[Pipeline, Depends(get_pipeline)],
    x_tick_secret: Annotated[str | None, Header()] = None,
) -> TickAccepted:
    """Called by pg_cron every 10 minutes with the shared secret. Answers at once; one pipeline
    step runs after the response. 404 while no secret is configured."""
    settings: Settings = request.app.state.settings
    if settings.tick_secret is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not Found")
    expected = settings.tick_secret.get_secret_value().encode()
    if not x_tick_secret or not hmac.compare_digest(x_tick_secret.encode(), expected):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "bad tick secret")
    lock = _tick_lock(request)
    if lock.locked():  # the previous tick is still running: skip, the next one comes soon
        return TickAccepted(accepted=False, busy=True)
    background.add_task(_tick_in_background, pipeline, lock)
    return TickAccepted(accepted=True)


@router.post("/api/admin/tick", tags=["admin"], responses={409: {}, 503: {}})
async def admin_tick(
    admin: AdminUser,
    request: Request,
    pipeline: Annotated[Pipeline, Depends(get_pipeline)],
    round_id: uuid.UUID | None = None,
) -> TickRun:
    """Run one tick now and wait for it ("run now" for demos). `round_id` limits it to one round.
    Paid AI calls inside still go through the budget guard."""
    lock = _tick_lock(request)
    if lock.locked():
        raise HTTPException(status.HTTP_409_CONFLICT, "a tick is already running")
    async with lock:
        try:
            report = await pipeline.tick(only_round=round_id)
        except (PoolTimeout, psycopg.Error) as exc:
            raise _db_unavailable("admin tick failed", exc) from exc
    log.info("admin tick", extra={"admin": str(admin.id), "tick": report.as_dict()})
    return TickRun(**report.as_dict())
