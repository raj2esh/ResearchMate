"""Paper upload, status, pages, sections and deletion (Phase 3). Every query is scoped to the caller."""

from __future__ import annotations

import base64
import uuid
from datetime import datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from researchmate.api.auth import CurrentUser, get_current_user
from researchmate.api.deps import get_conn, get_store
from researchmate.api.errors import ApiError
from researchmate.config import Settings, get_settings
from researchmate.core.ingestion.validation import ValidationError, sanitize_filename
from researchmate.services import ingestion
from researchmate.storage.base import BlobStore

router = APIRouter(prefix="/v1/papers", tags=["papers"])

User = Annotated[CurrentUser, Depends(get_current_user)]
Conn = Annotated[AsyncConnection, Depends(get_conn)]

VALIDATION_STATUS = {"empty_file": 400, "not_a_pdf": 415, "corrupted_pdf": 422, "file_too_large": 413}
PUBLIC_METADATA = (
    "title", "author", "subject", "keywords", "creator", "producer", "creation_date", "mod_date",
    "pdf_version", "page_count", "arxiv_id", "doi", "hidden_spans", "image_only_pages", "inferred_title",
)  # fmt: skip


class UploadResponse(BaseModel):
    paper_id: uuid.UUID
    status: str
    job_id: uuid.UUID | None
    deduplicated: bool
    already_uploaded: bool


class PaperSummary(BaseModel):
    id: uuid.UUID
    filename: str
    title: str | None
    status: str
    classification: str
    page_count: int | None
    created_at: datetime


class PaperList(BaseModel):
    items: list[PaperSummary]
    next_cursor: str | None


class DocumentInfo(BaseModel):
    sha256: str
    byte_size: int | None
    page_count: int | None
    parse_status: str
    error_code: str | None
    error: str | None
    needs_ocr: bool
    metadata: dict[str, Any]


class PaperDetail(PaperSummary):
    document: DocumentInfo
    warnings: list[str]


class Block(BaseModel):
    bbox: list[float]
    char_start: int
    char_end: int
    block_type: str


class PageOut(BaseModel):
    page_no: int
    page_label: str | None
    width: float | None
    height: float | None
    has_text_layer: bool
    char_start: int
    char_end: int
    text: str
    blocks: list[Block]


class SectionOut(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    heading: str
    number: str | None
    level: int
    kind: str | None
    page_start: int | None
    page_end: int | None
    char_start: int
    char_end: int
    source: str


class DeleteResponse(BaseModel):
    deleted: int
    job_ids: list[uuid.UUID]


@router.post("", status_code=202, response_model=UploadResponse)
async def upload(
    user: User,
    conn: Conn,
    file: Annotated[UploadFile, File(description="PDF file")],
    classification: Annotated[Literal["public", "confidential"], Form()],
    settings: Settings = Depends(get_settings),  # noqa: B008
    store: BlobStore = Depends(get_store),  # noqa: B008
) -> JSONResponse:
    max_bytes = settings.max_upload_mb * 1024 * 1024
    data = await file.read(max_bytes + 1)
    try:
        result = await ingestion.upload_paper(
            conn,
            store,
            settings,
            user_id=user.id,
            filename=sanitize_filename(file.filename),
            data=data,
            classification=classification,
        )
    except ValidationError as exc:
        raise ApiError(VALIDATION_STATUS.get(exc.code, 400), exc.code, exc.message) from exc
    body = UploadResponse(**result.__dict__)
    return JSONResponse(body.model_dump(mode="json"), status_code=200 if result.already_uploaded else 202)


def _encode_cursor(created_at: datetime, paper_id: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{created_at.isoformat()}|{paper_id}".encode()).decode()


def _decode_cursor(cursor: str) -> tuple[datetime, uuid.UUID]:
    try:
        ts, pid = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return datetime.fromisoformat(ts), uuid.UUID(pid)
    except (ValueError, UnicodeDecodeError) as exc:
        raise ApiError(400, "invalid_cursor", "Invalid pagination cursor") from exc


@router.get("", response_model=PaperList)
async def list_papers(
    user: User,
    conn: Conn,
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    cursor: str | None = None,
) -> PaperList:
    params: dict[str, Any] = {"u": user.id, "limit": limit + 1}
    where = "p.user_id = :u and p.deleted_at is null"
    if cursor:
        params["ts"], params["pid"] = _decode_cursor(cursor)
        where += " and (p.created_at, p.id) < (:ts, :pid)"
    rows = (
        await conn.execute(
            text(
                f"""
                select p.id, p.filename, p.title, p.status, p.classification, p.created_at, d.page_count
                from papers p join documents d on d.id = p.document_id
                where {where}
                order by p.created_at desc, p.id desc
                limit :limit
                """  # noqa: S608 - static where clause, values are bound
            ),
            params,
        )
    ).all()
    items = [PaperSummary(**r._mapping) for r in rows[:limit]]
    nxt = _encode_cursor(rows[limit - 1].created_at, rows[limit - 1].id) if len(rows) > limit else None
    return PaperList(items=items, next_cursor=nxt)


async def _own_paper(conn: AsyncConnection, user: CurrentUser, paper_id: uuid.UUID) -> Any:
    row = (
        await conn.execute(
            text(
                """
                select p.id, p.filename, p.title, p.status, p.classification, p.created_at, p.document_id,
                       d.sha256, d.byte_size, d.page_count, d.parse_status, d.parse_error_code, d.parse_error,
                       d.metadata
                from papers p join documents d on d.id = p.document_id
                where p.id = :p and p.user_id = :u and p.deleted_at is null
                """
            ),
            {"p": paper_id, "u": user.id},
        )
    ).one_or_none()
    if row is None:  # same response for "missing" and "someone else's": no existence leak
        raise ApiError(404, "paper_not_found", "Paper not found")
    return row


@router.get("/{paper_id}", response_model=PaperDetail)
async def get_paper(paper_id: uuid.UUID, user: User, conn: Conn) -> PaperDetail:
    r = await _own_paper(conn, user, paper_id)
    meta = {k: v for k, v in (r.metadata or {}).items() if k in PUBLIC_METADATA}
    warnings = []
    if r.parse_status == "needs_ocr":
        warnings.append("no_text_layer")
    if meta.get("image_only_pages"):
        warnings.append("image_only_pages")
    if meta.get("hidden_spans"):
        warnings.append("hidden_text_excluded")
    return PaperDetail(
        id=r.id,
        filename=r.filename,
        title=r.title,
        status=r.status,
        classification=r.classification,
        page_count=r.page_count,
        created_at=r.created_at,
        document=DocumentInfo(
            sha256=r.sha256,
            byte_size=r.byte_size,
            page_count=r.page_count,
            parse_status=r.parse_status,
            error_code=r.parse_error_code,
            error=r.parse_error,
            needs_ocr=r.parse_status == "needs_ocr",
            metadata=meta,
        ),
        warnings=warnings,
    )


def _require_parsed(row: Any) -> None:
    if row.parse_status not in ("parsed", "needs_ocr"):
        raise ApiError(409, "paper_not_ready", f"Paper is not ready (status: {row.status})")


@router.get("/{paper_id}/pages/{page_no}", response_model=PageOut)
async def get_page(paper_id: uuid.UUID, page_no: int, user: User, conn: Conn) -> PageOut:
    r = await _own_paper(conn, user, paper_id)
    _require_parsed(r)
    page = (
        await conn.execute(
            text(
                """
                select pg.page_no, pg.page_label, pg.width, pg.height, pg.has_text_layer, pg.char_start, pg.char_end,
                       substr(d.full_text, pg.char_start + 1, pg.char_end - pg.char_start) as text
                from pages pg join documents d on d.id = pg.document_id
                where pg.document_id = :d and pg.page_no = :n
                """
            ),
            {"d": r.document_id, "n": page_no},
        )
    ).one_or_none()
    if page is None:
        raise ApiError(404, "page_not_found", "Page not found")
    blocks = (
        await conn.execute(
            text(
                "select bbox, char_start, char_end, block_type from text_blocks "
                "where document_id = :d and page_no = :n order by char_start"
            ),
            {"d": r.document_id, "n": page_no},
        )
    ).all()
    return PageOut(**page._mapping, blocks=[Block(**b._mapping) for b in blocks])


@router.get("/{paper_id}/sections", response_model=list[SectionOut])
async def get_sections(paper_id: uuid.UUID, user: User, conn: Conn) -> list[SectionOut]:
    r = await _own_paper(conn, user, paper_id)
    _require_parsed(r)
    rows = (
        await conn.execute(
            text(
                "select id, parent_id, heading, number, level, kind, page_start, page_end, char_start, char_end, "
                "source from sections where document_id = :d order by ord"
            ),
            {"d": r.document_id},
        )
    ).all()
    return [SectionOut(**s._mapping) for s in rows]


@router.delete("/{paper_id}", status_code=202, response_model=DeleteResponse)
async def delete_paper(paper_id: uuid.UUID, user: User, conn: Conn) -> DeleteResponse:
    await _own_paper(conn, user, paper_id)
    job_ids = await ingestion.request_deletion(conn, user.id, [paper_id], "paper")
    return DeleteResponse(deleted=1, job_ids=job_ids)


@router.delete("", status_code=202, response_model=DeleteResponse)
async def delete_all_papers(
    user: User, conn: Conn, confirm: Annotated[Literal["delete-all"], Query()]
) -> DeleteResponse:
    ids = [
        r.id
        for r in (
            await conn.execute(text("select id from papers where user_id = :u and deleted_at is null"), {"u": user.id})
        ).all()
    ]
    job_ids = await ingestion.request_deletion(conn, user.id, ids, "all_papers")
    return DeleteResponse(deleted=len(ids), job_ids=job_ids)
