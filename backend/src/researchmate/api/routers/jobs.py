from __future__ import annotations

import uuid
from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from researchmate.api.auth import CurrentUser, get_current_user
from researchmate.api.deps import get_conn
from researchmate.api.errors import ApiError

router = APIRouter(prefix="/v1/jobs", tags=["jobs"])


class JobOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    attempts: int
    max_attempts: int
    error_code: str | None
    created_at: datetime
    finished_at: datetime | None


@router.get("/{job_id}", response_model=JobOut)
async def get_job(
    job_id: uuid.UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    conn: Annotated[AsyncConnection, Depends(get_conn)],
) -> JobOut:
    row = (
        await conn.execute(
            text(
                "select id, kind, status, attempts, max_attempts, error_code, created_at, finished_at "
                "from jobs where id = :j and user_id = :u"
            ),
            {"j": job_id, "u": user.id},
        )
    ).one_or_none()
    if row is None:
        raise ApiError(404, "job_not_found", "Job not found")
    return JobOut(**row._mapping)
