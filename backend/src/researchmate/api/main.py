"""FastAPI application factory. Run: uv run uvicorn researchmate.api.main:app"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from researchmate import __version__
from researchmate.api.errors import install_error_handlers
from researchmate.api.limits import BodySizeLimitMiddleware
from researchmate.api.routers import health, jobs, papers
from researchmate.config import Settings, get_settings

log = structlog.get_logger()


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the app. Passing settings (tests) overrides get_settings for routes and middleware."""
    settings = settings or get_settings()
    app = FastAPI(title="ResearchMate API", version=__version__, debug=settings.debug)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
    )

    @app.middleware("http")
    async def request_id(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        structlog.contextvars.bind_contextvars(request_id=rid)
        response = await call_next(request)
        response.headers["x-request-id"] = rid
        structlog.contextvars.clear_contextvars()
        return response

    # multipart overhead allowance on top of the file limit
    app.add_middleware(
        BodySizeLimitMiddleware,
        max_bytes=lambda: settings.max_upload_mb * 1024 * 1024 + 64 * 1024,
        paths=("/v1/papers",),
    )

    if settings is not get_settings():
        app.dependency_overrides[get_settings] = lambda: settings
    install_error_handlers(app)
    app.include_router(health.router)
    app.include_router(papers.router)
    app.include_router(jobs.router)
    log.info("app_started", environment=settings.environment.value, configured=settings.configured_names())
    return app


app = create_app()
