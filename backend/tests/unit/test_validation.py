import uuid

import pytest

from researchmate.core.ingestion.validation import (
    ValidationError,
    check_pdf_bytes,
    sanitize_filename,
    sha256_hex,
    storage_key_for,
)
from tests.fixtures import pdf_factory as f

MB = 1024 * 1024


def code_of(data: bytes, max_bytes: int = 50 * MB) -> str | None:
    try:
        check_pdf_bytes(data, max_bytes)
    except ValidationError as exc:
        return exc.code
    return None


def test_valid_pdf_passes() -> None:
    assert code_of(f.simple_pdf()) is None


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"", "empty_file"),
        (f.PNG_BYTES, "not_a_pdf"),
        (b"just some text pretending to be a pdf", "not_a_pdf"),
        (b"<html><body>%PDF-1.7 later</body></html>" + b" " * 2000, "not_a_pdf"),
        (f.truncated_pdf(), "corrupted_pdf"),
    ],
)
def test_rejections(data: bytes, code: str) -> None:
    assert code_of(data) == code


def test_oversized_rejected() -> None:
    data = f.simple_pdf()
    assert code_of(data, max_bytes=len(data) - 1) == "file_too_large"
    assert code_of(data, max_bytes=len(data)) is None


@pytest.mark.parametrize(
    ("raw", "clean"),
    [
        ("../../etc/passwd.pdf", "passwd.pdf"),
        ("C:\\Users\\x\\paper.pdf", "paper.pdf"),
        ("a\x00b\x1fc.pdf", "a_b_c.pdf"),
        ("", "document.pdf"),
        (None, "document.pdf"),
        ("...", "document.pdf"),
        ("x" * 500 + ".pdf", "x" * 200),
    ],
)
def test_sanitize_filename(raw: str | None, clean: str) -> None:
    assert sanitize_filename(raw) == clean


def test_storage_key_only_from_server_values() -> None:
    h = sha256_hex(b"abc")
    doc = uuid.uuid4()
    assert storage_key_for(h, doc) == f"documents/{h[:2]}/{h}/{doc}.pdf"
    assert storage_key_for(h, doc) != storage_key_for(h, uuid.uuid4())  # one object per document row
    for bad in ("../" + h[3:], h.upper(), "x" * 64, h[:-1]):
        with pytest.raises(ValueError):
            storage_key_for(bad, doc)
    with pytest.raises(ValueError):
        storage_key_for(h, "../../etc")  # type: ignore[arg-type]
