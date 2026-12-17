"""App factory. Run: uv run uvicorn crowdcomic.main:app --reload"""

import logging
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from crowdcomic.ai.router import ModelRouter
from crowdcomic.ai.service import fake_adapters, open_adapters
from crowdcomic.api.routes import router
from crowdcomic.auth import TokenVerifier
from crowdcomic.db.pool import open_pool
from crowdcomic.logging_setup import configure_logging, request_id_var
from crowdcomic.settings import Settings, get_settings
from crowdcomic.storage import asset_store

log = logging.getLogger("crowdcomic.http")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        app.state.pool = None
        if settings.database_url is not None:
            app.state.pool = await open_pool(settings.database_url.get_secret_value())
        else:
            log.warning("DATABASE_URL not set; DB-backed endpoints return 503")
        secret = settings.supabase_secret_key
        try:
            async with (
                open_adapters(settings) as adapters,
                httpx.AsyncClient(timeout=httpx.Timeout(60.0, connect=5.0)) as storage_http,
            ):
                if settings.ai_mode == "real":
                    app.state.adapters = adapters
                app.state.assets = asset_store(
                    settings.supabase_url,
                    secret.get_secret_value() if secret else None,
                    storage_http,
                )
                yield
        finally:
            if app.state.pool is not None:
                await app.state.pool.close()

    app = FastAPI(
        title="CrowdComic API",
        lifespan=lifespan,
        docs_url="/docs" if settings.env != "prod" else None,
        redoc_url=None,
    )
    app.state.settings = settings
    app.state.pool = None
    app.state.router = ModelRouter.load()  # fails fast on a bad models.yaml
    # Real adapters (AI_MODE=real) replace these at startup; they need an HTTP client.
    app.state.adapters = fake_adapters()
    app.state.assets = None  # the comic-assets bucket client, set at startup when configured
    app.state.verifier = TokenVerifier(settings.supabase_url) if settings.supabase_url else None

    @app.middleware("http")
    async def request_context(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        incoming = request.headers.get("x-request-id", "")
        rid = incoming if 0 < len(incoming) <= 64 and incoming.isprintable() else uuid.uuid4().hex
        token = request_id_var.set(rid)
        start = time.perf_counter()
        try:
            response = await call_next(request)
        except Exception:
            log.exception("unhandled error", extra={"path": request.url.path})
            raise
        finally:
            request_id_var.reset(token)
        response.headers["X-Request-ID"] = rid
        log.info(
            "request",
            extra={
                "request_id": rid,
                "method": request.method,
                "path": request.url.path,
                "status": response.status_code,
                "duration_ms": round((time.perf_counter() - start) * 1000, 1),
            },
        )
        return response

    # Added after the request-id middleware so it wraps it (CORS headers on every response).
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "PATCH", "DELETE"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
        expose_headers=["X-Request-ID"],
        max_age=600,
    )
    app.include_router(router)
    return app


app = create_app()
