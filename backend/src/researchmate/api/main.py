"""FastAPI application factory. Run: uv run uvicorn researchmate.api.main:app"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable

import structlog
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from researchmate import __version__
from researchmate.api.errors import install_error_handlers
from researchmate.api.routers import health
from researchmate.config import get_settings

log = structlog.get_logger()


def create_app() -> FastAPI:
    settings = get_settings()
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

    install_error_handlers(app)
    app.include_router(health.router)
    log.info("app_started", environment=settings.environment.value, configured=settings.configured_names())
    return app


app = create_app()
