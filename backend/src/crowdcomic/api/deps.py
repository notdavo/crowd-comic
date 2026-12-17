import logging
from typing import Annotated

import psycopg
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from psycopg_pool import AsyncConnectionPool, PoolTimeout

from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import AI, Adapters, build_ai
from crowdcomic.auth import InvalidToken, JwksUnavailable, TokenVerifier
from crowdcomic.budget.ledger import BudgetLedger, PgBudgetLedger
from crowdcomic.db.app_settings import PgAppSettings, SettingsReader
from crowdcomic.db.submissions import PgSubmissions, SubmissionRepo
from crowdcomic.db.users import PgUsers, UserRecord, UserRepo
from crowdcomic.pipeline.store import PgPipeline
from crowdcomic.pipeline.tick import Pipeline

log = logging.getLogger(__name__)


def get_pool(request: Request) -> AsyncConnectionPool | None:
    pool: AsyncConnectionPool | None = request.app.state.pool
    return pool


def _require_pool(request: Request) -> AsyncConnectionPool:
    pool = get_pool(request)
    if pool is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database not configured")
    return pool


def get_settings_reader(request: Request) -> SettingsReader:
    return PgAppSettings(_require_pool(request))


def get_user_repo(request: Request) -> UserRepo:
    return PgUsers(_require_pool(request))


def get_submission_repo(request: Request) -> SubmissionRepo:
    return PgSubmissions(_require_pool(request))


def get_budget_ledger(request: Request) -> BudgetLedger:
    return PgBudgetLedger(_require_pool(request))


def get_router(request: Request) -> ModelRouter:
    router: ModelRouter = request.app.state.router
    return router


def get_ai(
    request: Request,
    ledger: Annotated[BudgetLedger, Depends(get_budget_ledger)],
    router: Annotated[ModelRouter, Depends(get_router)],
) -> AI:
    """The guarded AI facade: the only way an endpoint can reach a model."""
    adapters: Adapters = request.app.state.adapters
    return build_ai(request.app.state.settings, ledger, router, adapters)


def get_pipeline(request: Request, ai: Annotated[AI, Depends(get_ai)]) -> Pipeline:
    pool = _require_pool(request)
    return Pipeline(
        PgPipeline(pool),
        PgSubmissions(pool),
        ai,
        PgAppSettings(pool),
        getattr(request.app.state, "assets", None),
    )


def get_verifier(request: Request) -> TokenVerifier:
    verifier: TokenVerifier | None = request.app.state.verifier
    if verifier is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "auth not configured")
    return verifier


_bearer = HTTPBearer(auto_error=False)


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(
        status.HTTP_401_UNAUTHORIZED, detail, headers={"WWW-Authenticate": "Bearer"}
    )


async def current_user(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    verifier: Annotated[TokenVerifier, Depends(get_verifier)],
    users: Annotated[UserRepo, Depends(get_user_repo)],
) -> UserRecord:
    """The signed-in, confirmed, not-banned user behind the bearer token."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise _unauthorized("not signed in")
    try:
        claims = await verifier.verify(creds.credentials)
    except InvalidToken as exc:
        log.info("token rejected", extra={"reason": str(exc)})
        raise _unauthorized("invalid or expired session") from exc
    except JwksUnavailable as exc:
        log.warning("jwks unavailable", extra={"error": str(exc)})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "auth unavailable") from exc
    try:
        user = await users.get(claims.user_id)
    except (PoolTimeout, psycopg.Error) as exc:
        log.warning("user lookup failed", extra={"error": type(exc).__name__})
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database unavailable") from exc
    if user is None:
        raise _unauthorized("account not found")
    if not user.confirmed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "email not confirmed")
    if user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "account suspended")
    return user


CurrentUser = Annotated[UserRecord, Depends(current_user)]


async def require_admin(user: CurrentUser) -> UserRecord:
    if user.role != "admin":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "admin only")
    return user


AdminUser = Annotated[UserRecord, Depends(require_admin)]
