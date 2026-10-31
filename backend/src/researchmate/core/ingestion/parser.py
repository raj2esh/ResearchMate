"""PyMuPDF parser. Runs INSIDE the sandbox process (see runner.py) — never call it on untrusted bytes in the
API or worker process directly.

Only text, layout and document metadata are read. Embedded files, JavaScript, links, annotations and form
actions are never accessed or executed.
"""

from __future__ import annotations

import re
from typing import Any

import pymupdf

from researchmate.core.ingestion.layout import order_blocks
from researchmate.core.ingestion.models import (
    ParsedBlock,
    ParsedDocument,
    ParsedLine,
    ParsedPage,
    PdfMetadata,
    TocEntry,
)
from researchmate.core.ingestion.normalize import joins_hyphenated, normalize_line

BOLD_FLAG = 16
HIDDEN_SIZE = 1.0  # spans smaller than this (pt) are treated as hidden text and excluded
MAX_TEXT_CHARS = 5_000_000

ARXIV_RE = re.compile(r"arXiv:\s?(\d{4}\.\d{4,5}(?:v\d+)?)", re.IGNORECASE)
DOI_RE = re.compile(r"\b(10\.\d{4,9}/[^\s\"<>]+[^\s\"<>.,;])")
BAD_META_TITLE = re.compile(r"^(untitled|microsoft word|document\d*|\s*)$|\.(docx?|tex|dvi|pdf)$", re.IGNORECASE)


class ParseRejected(Exception):
    """Deterministic rejection (do not retry)."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


def _clean(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = normalize_line(value)
    return value or None


def _span_is_bold(span: dict[str, Any]) -> bool:
    return bool(span.get("flags", 0) & BOLD_FLAG) or "bold" in str(span.get("font", "")).lower()


def parse_pdf_bytes(data: bytes, max_pages: int) -> ParsedDocument:
    try:
        doc = pymupdf.open(stream=data, filetype="pdf")  # type: ignore[no-untyped-call]
    except Exception as exc:  # noqa: BLE001 - any open failure means unusable input
        raise ParseRejected("corrupted_pdf", f"PDF could not be opened: {type(exc).__name__}") from exc
    with doc:
        if not doc.is_pdf:
            raise ParseRejected("not_a_pdf", "Not a PDF document")
        if doc.needs_pass or doc.is_encrypted:
            raise ParseRejected("encrypted_pdf", "Password-protected or encrypted PDFs are not supported")
        if doc.page_count == 0:
            raise ParseRejected("empty_pdf", "PDF has no pages")
        if doc.page_count > max_pages:
            raise ParseRejected("too_many_pages", f"PDF has {doc.page_count} pages (limit {max_pages})")
        return _extract(doc)


def _extract(doc: Any) -> ParsedDocument:
    parts: list[str] = []
    pos = 0
    pages: list[ParsedPage] = []
    hidden = 0
    image_only: list[int] = []
    title_candidates: list[tuple[float, str]] = []

    def emit(text: str) -> tuple[int, int]:
        nonlocal pos
        start = pos
        parts.append(text)
        pos += len(text)
        if pos > MAX_TEXT_CHARS:
            raise ParseRejected("text_too_large", "Extracted text exceeds the size limit")
        return start, pos

    page: Any
    for index, page in enumerate(doc):
        page_no = index + 1
        try:
            raw = page.get_text("dict", flags=pymupdf.TEXT_PRESERVE_WHITESPACE | pymupdf.TEXT_MEDIABOX_CLIP)
        except Exception as exc:  # noqa: BLE001
            raise ParseRejected("corrupted_pdf", f"Page {page_no} could not be read") from exc
        text_blocks = [b for b in raw.get("blocks", []) if b.get("type") == 0]
        has_images = bool(page.get_images(full=False))  # xref list only; image data is never decoded
        ordered = order_blocks([(list(b["bbox"]), b) for b in text_blocks], float(page.rect.width))

        page_start: int | None = None
        blocks: list[ParsedBlock] = []
        for raw_block in ordered:
            lines_in: list[tuple[str, float, bool, list[float]]] = []
            for raw_line in raw_block.get("lines", []):
                spans = []
                for span in raw_line.get("spans", []):
                    if span.get("size", 0) < HIDDEN_SIZE:
                        if span.get("text", "").strip():
                            hidden += 1
                        continue
                    spans.append(span)
                text = normalize_line("".join(s.get("text", "") for s in spans))
                if not text:
                    continue
                size = max(float(s.get("size", 0)) for s in spans)
                bold = sum(len(s.get("text", "")) for s in spans if _span_is_bold(s)) * 2 >= len(text)
                lines_in.append((text, size, bold, [float(v) for v in raw_line["bbox"]]))
            if not lines_in:
                continue
            if pos > 0:
                emit("\n\n")  # separates blocks, and pages; never emitted before the first text
            if page_start is None:
                page_start = pos
            block_start = pos
            lines: list[ParsedLine] = []
            for i, (text, size, bold, bbox) in enumerate(lines_in):
                if i > 0:
                    prev = lines_in[i - 1][0]
                    if joins_hyphenated(prev, text):
                        # drop the trailing hyphen already emitted and continue the word
                        parts[-1] = parts[-1][:-1]
                        pos -= 1
                        lines[-1].char_end -= 1
                        lines[-1].text = lines[-1].text[:-1]
                    else:
                        emit("\n")
                start, end = emit(text)
                lines.append(ParsedLine(text=text, size=size, bold=bold, bbox=bbox, char_start=start, char_end=end))
                if page_no == 1 and 3 <= len(text) <= 250:
                    title_candidates.append((size, text))
            blocks.append(
                ParsedBlock(
                    bbox=[float(v) for v in raw_block["bbox"]],
                    char_start=block_start,
                    char_end=pos,
                    lines=lines,
                )
            )
        has_text = bool(blocks)
        if not has_text and has_images:
            image_only.append(page_no)
        label = page.get_label() or None
        pages.append(
            ParsedPage(
                page_no=page_no,
                label=label,
                width=float(page.rect.width),
                height=float(page.rect.height),
                rotation=int(page.rotation),
                char_start=pos if page_start is None else page_start,
                char_end=pos,
                has_text_layer=has_text,
                blocks=blocks,
            )
        )

    full_text = "".join(parts)
    meta = doc.metadata or {}
    toc = []
    for item in doc.get_toc(simple=True):
        level, title, page = item[0], _clean(item[1]), item[2]
        if title and 1 <= int(page) <= doc.page_count:
            toc.append(TocEntry(level=int(level), title=title[:300], page=int(page)))
    head = full_text[:20000]
    arxiv = ARXIV_RE.search(head)
    doi = DOI_RE.search(head)
    meta_title = _clean(meta.get("title"))
    if meta_title and BAD_META_TITLE.search(meta_title):
        meta_title = None
    inferred = None
    if title_candidates:
        # a title must be set clearly larger than the page-1 body text; otherwise we do not guess
        sizes = sorted(size for size, _ in title_candidates)
        median = sizes[len(sizes) // 2]
        biggest = sizes[-1]
        if biggest >= median + 2.0:
            inferred = " ".join(t for size, t in title_candidates if size == biggest)[:300] or None
    fmt = _clean(meta.get("format"))
    return ParsedDocument(
        parser="pymupdf",
        parser_version=str(pymupdf.VersionBind),
        metadata=PdfMetadata(
            title=meta_title,
            author=_clean(meta.get("author")),
            subject=_clean(meta.get("subject")),
            keywords=_clean(meta.get("keywords")),
            creator=_clean(meta.get("creator")),
            producer=_clean(meta.get("producer")),
            creation_date=_clean(meta.get("creationDate")),
            mod_date=_clean(meta.get("modDate")),
            pdf_version=fmt.removeprefix("PDF ").strip() if fmt else None,
            page_count=doc.page_count,
            toc=toc,
            arxiv_id=arxiv.group(1) if arxiv else None,
            doi=doi.group(1) if doi else None,
            hidden_spans=hidden,
            image_only_pages=image_only,
        ),
        pages=pages,
        full_text=full_text,
        inferred_title=inferred,
    )
