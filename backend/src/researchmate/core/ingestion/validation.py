"""Cheap pre-parse checks on raw upload bytes. Real structural validation happens in the sandboxed parser."""

from __future__ import annotations

import hashlib
import re
import unicodedata
import uuid

PDF_MAGIC = b"%PDF-"
# Strict: the header must be at byte 0. The PDF spec tolerates leading junk, but accepting it would let
# polyglot files (e.g. HTML with an embedded "%PDF-") through; real papers start with the header.
EOF_WINDOW = 2048


class ValidationError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


def check_pdf_bytes(data: bytes, max_bytes: int) -> None:
    """Reject empty, oversized, or non-PDF content (by signature, not by extension or declared MIME type)."""
    if not data:
        raise ValidationError("empty_file", "The uploaded file is empty")
    if len(data) > max_bytes:
        raise ValidationError("file_too_large", f"File exceeds {max_bytes // (1024 * 1024)} MB")
    if not data.startswith(PDF_MAGIC):
        raise ValidationError("not_a_pdf", "File signature is not PDF")
    if b"%%EOF" not in data[-EOF_WINDOW:]:
        raise ValidationError("corrupted_pdf", "PDF end-of-file marker missing (truncated or corrupted file)")


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


_UNSAFE = re.compile(r"[\x00-\x1f\x7f/\\]")


def sanitize_filename(name: str | None, max_len: int = 200) -> str:
    """Display-only filename: strip directories and control characters. Never used to build storage paths."""
    if not name:
        return "document.pdf"
    name = unicodedata.normalize("NFKC", name)
    name = name.replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE.sub("_", name).strip(" .")
    if not name:
        return "document.pdf"
    return name[:max_len]


def storage_key_for(sha256: str, document_id: uuid.UUID) -> str:
    """Storage path built only from server-generated values (hash + document id), never from user input.

    One object per document row: two documents with the same bytes (different dedupe scopes) never share a file,
    so deleting one can never remove the other's.
    """
    if not re.fullmatch(r"[0-9a-f]{64}", sha256):
        raise ValueError("invalid sha256")
    return f"documents/{sha256[:2]}/{sha256}/{uuid.UUID(str(document_id))}.pdf"
