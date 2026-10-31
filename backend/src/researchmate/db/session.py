from __future__ import annotations

import asyncio

from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine

from researchmate.config import get_settings

# asyncpg connections are bound to the event loop that created them, so keep one engine per loop
# (the API server, the worker and test clients may each run their own loop).
_engines: dict[int, AsyncEngine] = {}


def to_async_url(url: str) -> str:
    for prefix in ("postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+asyncpg://" + url[len(prefix) :]
    return url


def get_engine() -> AsyncEngine:
    loop_id = id(asyncio.get_running_loop())
    engine = _engines.get(loop_id)
    if engine is None:
        settings = get_settings()
        if settings.database_url is None:
            raise RuntimeError("DATABASE_URL is not set")
        engine = create_async_engine(
            to_async_url(settings.database_url.get_secret_value()), pool_pre_ping=True, pool_size=5
        )
        _engines[loop_id] = engine
    return engine


async def dispose_engines() -> None:
    for engine in list(_engines.values()):
        await engine.dispose()
    _engines.clear()
