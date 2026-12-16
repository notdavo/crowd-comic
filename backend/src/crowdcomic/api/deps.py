from fastapi import HTTPException, Request, status
from psycopg_pool import AsyncConnectionPool

from crowdcomic.db.app_settings import PgAppSettings, SettingsReader


def get_pool(request: Request) -> AsyncConnectionPool | None:
    pool: AsyncConnectionPool | None = request.app.state.pool
    return pool


def get_settings_reader(request: Request) -> SettingsReader:
    pool = get_pool(request)
    if pool is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database not configured")
    return PgAppSettings(pool)
