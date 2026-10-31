from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text

from researchmate import __version__
from researchmate.config import Settings, get_settings
from researchmate.db.session import get_engine

router = APIRouter(prefix="/v1/health", tags=["health"])


@router.get("")
async def health() -> dict[str, str]:
    return {"status": "ok", "version": __version__}


@router.get("/ready")
async def ready(settings: Settings = Depends(get_settings)) -> JSONResponse:  # noqa: B008
    checks: dict[str, str] = {}
    try:
        async with get_engine().connect() as conn:
            await conn.execute(text("select 1"))
            has_vector = (
                await conn.execute(text("select count(*) from pg_extension where extname = 'vector'"))
            ).scalar_one()
        checks["database"] = "ok"
        checks["pgvector"] = "ok" if has_vector else "missing"
    except Exception as exc:  # noqa: BLE001 - report any DB failure as not ready
        checks["database"] = f"error: {type(exc).__name__}"
    checks["external_llm"] = "enabled" if settings.external_llm_enabled else "disabled"
    ok = checks.get("database") == "ok" and checks.get("pgvector") == "ok"
    return JSONResponse(
        {"status": "ok" if ok else "degraded", "checks": checks}, status_code=200 if ok else 503
    )
