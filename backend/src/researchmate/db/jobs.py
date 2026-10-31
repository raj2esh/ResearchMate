"""Postgres-backed job queue (architecture §7): SELECT ... FOR UPDATE SKIP LOCKED with leases and retries."""

from __future__ import annotations

import json
import uuid
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

LEASE_SECONDS = 300
RETRY_BACKOFF_SECONDS = 30


@dataclass(frozen=True)
class Job:
    id: uuid.UUID
    kind: str
    payload: dict[str, Any]
    attempts: int
    max_attempts: int


async def enqueue(
    conn: AsyncConnection,
    kind: str,
    payload: dict[str, Any],
    *,
    user_id: uuid.UUID | None,
    document_id: uuid.UUID | None = None,
    idempotency_key: str | None = None,
    priority: int = 100,
) -> uuid.UUID:
    row = (
        await conn.execute(
            text(
                """
                insert into jobs (kind, payload, user_id, document_id, idempotency_key, priority)
                values (:kind, cast(:payload as jsonb), :user_id, :document_id, :key, :priority)
                on conflict (idempotency_key) do update set idempotency_key = excluded.idempotency_key
                returning id
                """
            ),
            {
                "kind": kind,
                "payload": json.dumps(payload),
                "user_id": user_id,
                "document_id": document_id,
                "key": idempotency_key,
                "priority": priority,
            },
        )
    ).one()
    return uuid.UUID(str(row.id))


async def claim(conn: AsyncConnection, worker_id: str, kinds: list[str] | None = None) -> Job | None:
    """Claim the next runnable job. Also reclaims running jobs whose lease expired (crashed worker)."""
    row = (
        await conn.execute(
            text(
                """
                with next_job as (
                  select id from jobs
                  where ((status = 'queued' and run_after <= now())
                         or (status = 'running' and locked_until < now()))
                    and (cast(:kinds as text[]) is null or kind = any(cast(:kinds as text[])))
                  order by priority, run_after
                  for update skip locked
                  limit 1
                )
                update jobs j set status = 'running', locked_by = :worker, attempts = j.attempts + 1,
                       locked_until = now() + make_interval(secs => :lease)
                from next_job where j.id = next_job.id
                returning j.id, j.kind, j.payload, j.attempts, j.max_attempts
                """
            ),
            {"worker": worker_id, "lease": LEASE_SECONDS, "kinds": kinds},
        )
    ).one_or_none()
    if row is None:
        return None
    return Job(
        id=uuid.UUID(str(row.id)),
        kind=row.kind,
        payload=dict(row.payload),
        attempts=row.attempts,
        max_attempts=row.max_attempts,
    )


async def complete(conn: AsyncConnection, job_id: uuid.UUID) -> None:
    await conn.execute(
        text(
            "update jobs set status = 'done', finished_at = now(), locked_by = null, locked_until = null where id = :id"
        ),
        {"id": job_id},
    )


async def fail(conn: AsyncConnection, job: Job, code: str, message: str, *, retryable: bool) -> bool:
    """Record a failure. Returns True if the job will be retried."""
    retry = retryable and job.attempts < job.max_attempts
    await conn.execute(
        text(
            """
            update jobs set
              status = case when :retry then 'queued' else 'failed' end,
              run_after = now() + make_interval(secs => :backoff),
              finished_at = case when :retry then null else now() end,
              locked_by = null, locked_until = null,
              error_code = :code, error = :message
            where id = :id
            """
        ),
        {
            "retry": retry,
            "backoff": RETRY_BACKOFF_SECONDS * job.attempts,
            "code": code,
            "message": message[:1000],
            "id": job.id,
        },
    )
    return retry
