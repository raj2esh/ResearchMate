"""Data exchanged between the sandboxed parser process and the main process.

All char offsets refer to ParsedDocument.full_text (normalised text). Page numbers are 1-based physical pages.
"""

from __future__ import annotations

from pydantic import BaseModel, Field


class ParsedLine(BaseModel):
    text: str
    size: float
    bold: bool
    bbox: list[float]
    char_start: int
    char_end: int


class ParsedBlock(BaseModel):
    bbox: list[float]
    char_start: int
    char_end: int
    block_type: str = "text"
    lines: list[ParsedLine]


class ParsedPage(BaseModel):
    page_no: int
    label: str | None
    width: float
    height: float
    rotation: int
    char_start: int
    char_end: int
    has_text_layer: bool
    blocks: list[ParsedBlock]


class TocEntry(BaseModel):
    level: int
    title: str
    page: int


class PdfMetadata(BaseModel):
    title: str | None = None
    author: str | None = None
    subject: str | None = None
    keywords: str | None = None
    creator: str | None = None
    producer: str | None = None
    creation_date: str | None = None
    mod_date: str | None = None
    pdf_version: str | None = None
    page_count: int
    toc: list[TocEntry] = Field(default_factory=list)
    arxiv_id: str | None = None
    doi: str | None = None
    hidden_spans: int = 0  # spans with near-zero font size (possible hidden text), excluded from full_text
    image_only_pages: list[int] = Field(default_factory=list)


class ParsedDocument(BaseModel):
    parser: str
    parser_version: str
    metadata: PdfMetadata
    pages: list[ParsedPage]
    full_text: str
    inferred_title: str | None = None


class SectionNode(BaseModel):
    heading: str
    number: str | None
    level: int
    kind: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    ord: int
    parent_ord: int | None
    source: str  # "toc" | "heuristic"
