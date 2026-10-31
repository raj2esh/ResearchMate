"""Background worker. Run: uv run python -m researchmate.worker"""

from __future__ import annotations

import asyncio
import os
import signal
import socket

import structlog

from researchmate.config import Settings, get_settings
from researchmate.db import jobs
from researchmate.db.session import dispose_engines, get_engine
from researchmate.services import ingestion
from researchmate.storage.factory import get_blob_store

log = structlog.get_logger()
POLL_SECONDS = 2.0


def worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


async def run_once(settings: Settings, wid: str | None = None) -> bool:
    """Claim and process one job. Returns False when the queue is empty."""
    engine = get_engine()
    async with engine.begin() as conn:
        job = await jobs.claim(conn, wid or worker_id())
    if job is None:
        return False
    store = get_blob_store(settings)
    log.info("job_start", job_id=str(job.id), kind=job.kind, attempt=job.attempts)
    try:
        if job.kind == ingestion.INGEST:
            await ingestion.process_ingest(engine, store, settings, job)
        elif job.kind == ingestion.PURGE:
            await ingestion.process_purge(engine, store, job)
        else:
            async with engine.begin() as conn:
                await jobs.fail(conn, job, "unknown_job_kind", job.kind, retryable=False)
    except Exception as exc:  # noqa: BLE001 - unexpected failure: keep the worker alive, retry the job
        log.exception("job_error", job_id=str(job.id))
        async with engine.begin() as conn:
            retry = await jobs.fail(conn, job, "internal_error", type(exc).__name__, retryable=True)
        if not retry:
            await ingestion.on_permanent_failure(engine, job, "internal_error", type(exc).__name__)
    return True


async def run_forever() -> None:
    settings = get_settings()
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    log.info("worker_started", worker=worker_id())
    while not stop.is_set():
        processed = await run_once(settings)
        if not processed:
            try:
                await asyncio.wait_for(stop.wait(), timeout=POLL_SECONDS)
            except TimeoutError:
                pass
    await dispose_engines()
    log.info("worker_stopped")
