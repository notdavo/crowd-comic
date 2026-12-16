"""Async psycopg connection pool, opened in the app lifespan."""

import logging

from psycopg_pool import AsyncConnectionPool

log = logging.getLogger(__name__)


async def open_pool(conninfo: str) -> AsyncConnectionPool:
    # Session pooler (port 5432) keeps server-side state per client connection, so prepared
    # statements are fine. Don't block startup if the DB is briefly unreachable.
    pool = AsyncConnectionPool(
        conninfo,
        min_size=1,
        max_size=5,
        open=False,
        timeout=5,
        kwargs={"autocommit": True, "application_name": "crowdcomic-api"},
    )
    await pool.open(wait=False)
    log.info("db pool opened")
    return pool
