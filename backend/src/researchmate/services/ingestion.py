"""PDF ingestion: upload, sandboxed parsing, persistence, and deletion cleanup."""

from __future__ import annotations

import asyncio
import json
import uuid
from dataclasses import dataclass
from typing import Literal

import structlog
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from researchmate.config import Settings
from researchmate.core.ingestion.models import ParsedDocument
from researchmate.core.ingestion.runner import Rejected, SandboxError, run_sandboxed
from researchmate.core.ingestion.sections import detect_sections
from researchmate.core.ingestion.validation import check_pdf_bytes, sha256_hex, storage_key_for
from researchmate.db import jobs
from researchmate.storage.base import BlobStore

log = structlog.get_logger()

Classification = Literal["public", "confidential"]
INGEST = "ingest_document"
PURGE = "purge_paper"


@dataclass(frozen=True)
class UploadResult:
    paper_id: uuid.UUID
    status: str
    job_id: uuid.UUID | None
    deduplicated: bool  # parsed content shared with an identical earlier upload
    already_uploaded: bool  # this user already has this exact file


def dedupe_scope(user_id: uuid.UUID, classification: Classification) -> str:
    """Public documents are deduplicated across users; confidential ones only within their owner's account."""
    return "public" if classification == "public" else f"user:{user_id}"


def _paper_status_for(parse_status: str) -> str:
    return {"parsed": "ready", "needs_ocr": "ready", "failed": "failed"}.get(parse_status, "ingesting")


async def upload_paper(
    conn: AsyncConnection,
    store: BlobStore,
    settings: Settings,
    *,
    user_id: uuid.UUID,
    filename: str,
    data: bytes,
    classification: Classification,
) -> UploadResult:
    check_pdf_bytes(data, settings.max_upload_mb * 1024 * 1024)
    digest = sha256_hex(data)
    scope = dedupe_scope(user_id, classification)
    find = text("select id, parse_status from documents where sha256 = :h and dedupe_scope = :s for share")

    existing = (await conn.execute(find, {"h": digest, "s": scope})).one_or_none()

    if existing is None:
        doc_id = uuid.uuid4()
        key = storage_key_for(digest, doc_id)
        inserted = (
            await conn.execute(
                text(
                    """
                    insert into documents (id, sha256, dedupe_scope, storage_key, byte_size, parser, parser_version)
                    values (:id, :h, :s, :key, :size, 'pymupdf', 'pending')
                    on conflict (sha256, dedupe_scope) do nothing
                    returning id
                    """
                ),
                {"id": doc_id, "h": digest, "s": scope, "key": key, "size": len(data)},
            )
        ).one_or_none()
        if inserted is not None:
            # stored inside the open transaction: if this fails, the document row is rolled back too
            await store.put(key, data, "application/pdf")
            paper_id = await _insert_paper(conn, user_id, doc_id, filename, classification, "ingesting")
            job_id = await jobs.enqueue(
                conn,
                INGEST,
                {"document_id": str(doc_id)},
                user_id=user_id,
                document_id=doc_id,
                idempotency_key=f"ingest:{doc_id}",
            )
            return UploadResult(paper_id, "ingesting", job_id, deduplicated=False, already_uploaded=False)
        # lost a race with a concurrent identical upload: fall through to the shared-document path
        existing = (await conn.execute(find, {"h": digest, "s": scope})).one()

    doc_id = uuid.UUID(str(existing.id))
    own = (
        await conn.execute(
            text(
                "select id, status from papers where user_id = :u and document_id = :d and deleted_at is null "
                "order by created_at limit 1"
            ),
            {"u": user_id, "d": doc_id},
        )
    ).one_or_none()
    if own is not None:
        return UploadResult(uuid.UUID(str(own.id)), own.status, None, deduplicated=True, already_uploaded=True)
    status = _paper_status_for(existing.parse_status)
    paper_id = await _insert_paper(conn, user_id, doc_id, filename, classification, status)
    return UploadResult(paper_id, status, None, deduplicated=True, already_uploaded=False)


async def _insert_paper(
    conn: AsyncConnection,
    user_id: uuid.UUID,
    doc_id: uuid.UUID,
    filename: str,
    classification: Classification,
    status: str,
) -> uuid.UUID:
    row = (
        await conn.execute(
            text(
                """
                insert into papers (user_id, document_id, filename, title, classification, external_llm_allowed, status)
                select :u, :d, :f, d.title, :c, false, :s from documents d where d.id = :d
                returning id
                """
            ),
            {"u": user_id, "d": doc_id, "f": filename, "c": classification, "s": status},
        )
    ).one()
    return uuid.UUID(str(row.id))


# --------------------------------------------------------------------------------------------------- worker side


async def _set_failed(engine: AsyncEngine, doc_id: uuid.UUID, code: str, message: str) -> None:
    async with engine.begin() as conn:
        await conn.execute(
            text("update documents set parse_status = 'failed', parse_error_code = :c, parse_error = :m where id = :d"),
            {"c": code, "m": message[:1000], "d": doc_id},
        )
        await conn.execute(
            text("update papers set status = 'failed' where document_id = :d and deleted_at is null"),
            {"d": doc_id},
        )


async def process_ingest(engine: AsyncEngine, store: BlobStore, settings: Settings, job: jobs.Job) -> None:
    doc_id = uuid.UUID(job.payload["document_id"])
    async with engine.begin() as conn:
        doc = (
            await conn.execute(
                text("update documents set parse_status = 'parsing' where id = :d returning sha256, storage_key"),
                {"d": doc_id},
            )
        ).one_or_none()
        if doc is None:  # deleted before processing
            await jobs.complete(conn, job.id)
            return

    data = await store.get(doc.storage_key)
    if sha256_hex(data) != doc.sha256:
        await _set_failed(engine, doc_id, "storage_integrity", "Stored file does not match its hash")
        async with engine.begin() as conn:
            await jobs.fail(conn, job, "storage_integrity", "hash mismatch", retryable=False)
        return

    try:
        result = await asyncio.to_thread(
            run_sandboxed,
            data,
            timeout_s=settings.parser_timeout_s,
            memory_mb=settings.parser_memory_mb,
            max_pages=settings.max_pages,
        )
    except SandboxError as exc:
        async with engine.begin() as conn:
            retry = await jobs.fail(conn, job, exc.code, str(exc), retryable=True)
            if retry:
                await conn.execute(
                    text(
                        "update documents set parse_status = 'pending', parse_error_code = :c, parse_error = :m "
                        "where id = :d"
                    ),
                    {"c": exc.code, "m": str(exc), "d": doc_id},
                )
        if not retry:
            await _set_failed(engine, doc_id, exc.code, str(exc))
        log.warning("ingest_sandbox_error", document_id=str(doc_id), code=exc.code, retry=retry)
        return

    if isinstance(result, Rejected):
        await _set_failed(engine, doc_id, result.code, result.message)
        async with engine.begin() as conn:
            await jobs.fail(conn, job, result.code, result.message, retryable=False)
        log.info("ingest_rejected", document_id=str(doc_id), code=result.code)
        return

    try:
        async with engine.begin() as conn:
            await _persist(conn, doc_id, result)
            await jobs.complete(conn, job.id)
    except IntegrityError:  # document deleted while parsing
        async with engine.begin() as conn:
            await jobs.complete(conn, job.id)
        log.info("ingest_document_gone", document_id=str(doc_id))
        return
    log.info("ingest_done", document_id=str(doc_id), pages=len(result.pages))


async def _persist(conn: AsyncConnection, doc_id: uuid.UUID, parsed: ParsedDocument) -> None:
    # idempotent on retry: replace any partial earlier output
    for table in ("sections", "text_blocks", "pages"):
        await conn.execute(text(f"delete from {table} where document_id = :d"), {"d": doc_id})  # noqa: S608

    await conn.execute(
        text(
            """
            insert into pages (document_id, page_no, page_label, width, height, char_start, char_end, has_text_layer)
            values (:d, :n, :label, :w, :h, :s, :e, :t)
            """
        ),
        [
            {
                "d": doc_id,
                "n": p.page_no,
                "label": p.label,
                "w": p.width,
                "h": p.height,
                "s": p.char_start,
                "e": p.char_end,
                "t": p.has_text_layer,
            }
            for p in parsed.pages
        ],
    )
    blocks = [
        {"d": doc_id, "n": p.page_no, "bbox": b.bbox, "s": b.char_start, "e": b.char_end, "t": b.block_type}
        for p in parsed.pages
        for b in p.blocks
    ]
    if blocks:
        await conn.execute(
            text(
                "insert into text_blocks (document_id, page_no, bbox, char_start, char_end, block_type) "
                "values (:d, :n, :bbox, :s, :e, :t)"
            ),
            blocks,
        )

    ids: dict[int, uuid.UUID] = {}
    for node in detect_sections(parsed):
        ids[node.ord] = uuid.uuid4()
        await conn.execute(
            text(
                """
                insert into sections (id, document_id, parent_id, heading, number, level, kind,
                                      page_start, page_end, char_start, char_end, ord, source)
                values (:id, :d, :parent, :heading, :number, :level, :kind, :ps, :pe, :cs, :ce, :ord, :source)
                """
            ),
            {
                "id": ids[node.ord],
                "d": doc_id,
                "parent": ids.get(node.parent_ord) if node.parent_ord is not None else None,
                "heading": node.heading,
                "number": node.number,
                "level": node.level,
                "kind": node.kind,
                "ps": node.page_start,
                "pe": node.page_end,
                "cs": node.char_start,
                "ce": node.char_end,
                "ord": node.ord,
                "source": node.source,
            },
        )

    title = parsed.metadata.title or parsed.inferred_title
    status = "parsed" if parsed.full_text.strip() else "needs_ocr"
    await conn.execute(
        text(
            """
            update documents set full_text = :text, page_count = :pc, title = :title, parser = :parser,
                   parser_version = :pv, metadata = cast(:meta as jsonb), parse_status = :status,
                   parse_error_code = null, parse_error = null, parsed_at = now()
            where id = :d
            """
        ),
        {
            "text": parsed.full_text,
            "pc": parsed.metadata.page_count,
            "title": title,
            "parser": parsed.parser,
            "pv": parsed.parser_version,
            "meta": json.dumps({**parsed.metadata.model_dump(mode="json"), "inferred_title": parsed.inferred_title}),
            "status": status,
            "d": doc_id,
        },
    )
    await conn.execute(
        text(
            "update papers set status = 'ready', title = coalesce(title, :title) "
            "where document_id = :d and deleted_at is null"
        ),
        {"title": title, "d": doc_id},
    )


# -------------------------------------------------------------------------------------------------- deletion


async def request_deletion(
    conn: AsyncConnection, user_id: uuid.UUID, paper_ids: list[uuid.UUID], scope: str
) -> list[uuid.UUID]:
    """Hide the papers immediately and queue purge jobs. Returns the queued job ids."""
    job_ids = []
    for paper_id in paper_ids:
        request_id = (
            await conn.execute(
                text("insert into deletion_requests (user_id, scope, paper_id) values (:u, :s, :p) returning id"),
                {"u": user_id, "s": scope, "p": paper_id},
            )
        ).scalar_one()
        await conn.execute(
            text("update papers set deleted_at = now(), status = 'deleting' where id = :p and user_id = :u"),
            {"p": paper_id, "u": user_id},
        )
        job_ids.append(
            await jobs.enqueue(
                conn,
                PURGE,
                {"paper_id": str(paper_id), "deletion_request_id": str(request_id)},
                user_id=user_id,
                idempotency_key=f"purge:{paper_id}",
                priority=50,
            )
        )
    return job_ids


async def process_purge(engine: AsyncEngine, store: BlobStore, job: jobs.Job) -> None:
    paper_id = uuid.UUID(job.payload["paper_id"])
    request_id = uuid.UUID(job.payload["deletion_request_id"])
    # set by an earlier attempt whose DB purge committed but whose storage delete failed
    blob_to_delete: str | None = job.payload.get("blob_key")
    async with engine.begin() as conn:
        paper = (
            await conn.execute(text("delete from papers where id = :p returning document_id"), {"p": paper_id})
        ).one_or_none()
        if paper is not None:
            doc_id = paper.document_id
            remaining = (
                await conn.execute(text("select count(*) from papers where document_id = :d"), {"d": doc_id})
            ).scalar_one()
            if remaining == 0:
                doc = (
                    await conn.execute(text("delete from documents where id = :d returning storage_key"), {"d": doc_id})
                ).one_or_none()
                if doc is not None:
                    blob_to_delete = doc.storage_key
                    # remember the key in the same transaction, so a retry can finish the storage delete
                    await conn.execute(
                        text(
                            "update jobs set payload = payload || jsonb_build_object('blob_key', cast(:k as text)) "
                            "where id = :j"
                        ),
                        {"k": blob_to_delete, "j": job.id},
                    )
                await conn.execute(
                    text(
                        "update jobs set status = 'cancelled', finished_at = now() "
                        "where document_id = :d and status = 'queued'"
                    ),
                    {"d": doc_id},
                )
    # storage is deleted after the DB commit; a failure here leaves the job retryable
    if blob_to_delete is not None:
        await store.delete(blob_to_delete)
    async with engine.begin() as conn:
        await conn.execute(text("update deletion_requests set completed_at = now() where id = :r"), {"r": request_id})
        await jobs.complete(conn, job.id)


async def on_permanent_failure(engine: AsyncEngine, job: jobs.Job, code: str, message: str) -> None:
    """Called when a job fails for good, so no paper is left 'ingesting' and no deletion silently stalls."""
    if job.kind == INGEST:
        await _set_failed(engine, uuid.UUID(job.payload["document_id"]), code, message)
    elif job.kind == PURGE:
        async with engine.begin() as conn:
            await conn.execute(
                text("update deletion_requests set error = :m where id = :r"),
                {"m": f"{code}: {message}"[:1000], "r": uuid.UUID(job.payload["deletion_request_id"])},
            )
        log.error("purge_failed_permanently", job_id=str(job.id), code=code)
