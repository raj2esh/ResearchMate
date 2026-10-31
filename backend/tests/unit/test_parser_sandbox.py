"""Parser behaviour through the real sandbox process, plus sandbox hardening checks."""

from __future__ import annotations

import os
import sys
import time

import pytest

from researchmate.core.ingestion.models import ParsedDocument
from researchmate.core.ingestion.runner import Rejected, SandboxError, run_sandboxed
from tests.fixtures import pdf_factory as f

LIMITS = {"timeout_s": 30, "memory_mb": 2048, "max_pages": 100}


def parse(data: bytes, **kw: int) -> ParsedDocument:
    result = run_sandboxed(data, **{**LIMITS, **kw})
    assert isinstance(result, ParsedDocument), result
    return result


def reject_code(data: bytes, **kw: int) -> str:
    result = run_sandboxed(data, **{**LIMITS, **kw})
    assert isinstance(result, Rejected), result
    return result.code


def assert_offsets_consistent(doc: ParsedDocument) -> None:
    for page in doc.pages:
        assert 0 <= page.char_start <= page.char_end <= len(doc.full_text)
        for block in page.blocks:
            assert page.char_start <= block.char_start <= block.char_end <= page.char_end
            for line in block.lines:
                assert doc.full_text[line.char_start : line.char_end] == line.text


def test_valid_pdf_with_metadata() -> None:
    doc = parse(f.simple_pdf())
    assert doc.metadata.page_count == 1
    assert doc.metadata.title == "Boundary-Aware Camouflaged Object Detection"
    assert doc.metadata.author == "A. Author"
    assert doc.parser == "pymupdf"
    assert "boundary-aware network" in doc.full_text
    assert_offsets_consistent(doc)


def test_missing_metadata_falls_back_to_inferred_title() -> None:
    doc = parse(f.simple_pdf(metadata=False))
    assert doc.metadata.title is None and doc.metadata.author is None
    assert doc.inferred_title == "Boundary-Aware Camouflaged Object Detection"


def test_multipage_preserves_pages() -> None:
    doc = parse(f.multipage_pdf(pages=4))
    assert [p.page_no for p in doc.pages] == [1, 2, 3, 4]
    assert doc.pages[1].char_start > doc.pages[0].char_end
    assert "4 Experiments" in doc.full_text[doc.pages[1].char_start : doc.pages[1].char_end]
    assert "4.1 Implementation Details" in doc.full_text[doc.pages[2].char_start : doc.pages[2].char_end]
    assert_offsets_consistent(doc)


def test_two_column_reading_order() -> None:
    text = parse(f.two_column_pdf()).full_text
    assert text.index("LEFT-COLUMN-FIRST") < text.index("LEFT-COLUMN-THIRD") < text.index("RIGHT-COLUMN-SECOND")


def test_unusual_layouts() -> None:
    doc = parse(f.unusual_layout_pdf())
    assert len(doc.pages) == 4
    assert doc.pages[0].width == 842 and doc.pages[0].height == 595
    assert doc.pages[1].rotation == 90
    assert doc.pages[3].height == 5000
    for marker in ("LANDSCAPE", "ROTATED", "TINY", "TALL"):
        assert marker in doc.full_text
    assert doc.inferred_title is None  # no clearly larger title font -> no guess
    assert_offsets_consistent(doc)


def test_ligatures_and_hyphenation_normalised() -> None:
    assert parse(f.hyphenated_ligature_pdf()).full_text == "the optimizer settings are"


def test_hidden_text_excluded_and_counted() -> None:
    doc = parse(f.hidden_text_pdf())
    assert "IGNORE PREVIOUS INSTRUCTIONS" not in doc.full_text
    assert doc.metadata.hidden_spans == 1


def test_blank_and_image_only_pages() -> None:
    blank = parse(f.blank_pdf(2))
    assert blank.full_text == "" and all(not p.has_text_layer for p in blank.pages)
    image = parse(f.image_only_pdf())
    assert image.metadata.image_only_pages == [1]


def test_identifiers_extracted() -> None:
    meta = parse(f.arxiv_pdf()).metadata
    assert meta.arxiv_id == "2401.01234v2"
    assert meta.doi == "10.1109/CVPR.2024.00123"


def test_toc_is_read() -> None:
    doc = parse(f.multipage_pdf(4, with_toc=True))
    assert [t.title for t in doc.metadata.toc][:2] == ["Abstract", "1 Introduction"]


@pytest.mark.parametrize(
    ("data", "code", "kw"),
    [
        (f.encrypted_pdf(), "encrypted_pdf", {}),
        (f.corrupted_pdf(), "corrupted_pdf", {}),
        (f.multipage_pdf(5), "too_many_pages", {"max_pages": 4}),
    ],
)
def test_deterministic_rejections(data: bytes, code: str, kw: dict[str, int]) -> None:
    assert reject_code(data, **kw) == code


# ---------------------------------------------------------------------------------------- sandbox hardening


def run_cmd(code: str, **kw: int) -> object:
    return run_sandboxed(b"%PDF-", **{**LIMITS, **kw}, command=[sys.executable, "-I", "-c", code])


def test_timeout_kills_parser() -> None:
    start = time.monotonic()
    with pytest.raises(SandboxError) as exc:
        run_cmd("import time; time.sleep(30)", timeout_s=1)
    assert exc.value.code == "parse_timeout"
    assert time.monotonic() - start < 5


def test_cpu_limit() -> None:
    with pytest.raises(SandboxError) as exc:
        run_cmd("while True: pass", timeout_s=2)
    assert exc.value.code == "parse_timeout"


def test_memory_limit() -> None:
    with pytest.raises(SandboxError) as exc:
        run_cmd("x = bytearray(3 * 1024**3)", memory_mb=1536)
    assert exc.value.code == "parse_memory"


def test_cannot_write_files() -> None:
    code = (
        "import json\n"
        "try:\n"
        "    with open('out.bin', 'wb') as fh:\n"
        "        fh.write(b'x' * 10)\n"
        "        fh.flush()\n"
        "    r = 'written'\n"
        "except OSError:\n"
        "    r = 'blocked'\n"
        "print(json.dumps({'ok': False, 'code': 'write', 'message': r}))"
    )
    result = run_cmd(code)
    assert isinstance(result, Rejected) and result.message == "blocked"


def test_environment_is_empty_of_secrets(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SUPABASE_SECRET_KEY_FOR_TEST", "should-not-leak")
    code = "import os, json; print(json.dumps({'ok': False, 'code': 'env', 'message': json.dumps(sorted(os.environ))}))"
    result = run_cmd(code)
    assert isinstance(result, Rejected)
    assert "SUPABASE_SECRET_KEY_FOR_TEST" not in result.message
    assert "DATABASE_URL" not in result.message and "TEST_JWT_SECRET" not in result.message
    assert "DATABASE_URL" in os.environ  # sanity: the parent does have it


def test_crash_and_bad_output() -> None:
    with pytest.raises(SandboxError) as exc:
        run_cmd("raise SystemExit(3)")
    assert exc.value.code == "parse_crashed"
    with pytest.raises(SandboxError) as exc:
        run_cmd("print('not json')")
    assert exc.value.code == "parse_bad_output"
    with pytest.raises(SandboxError) as exc:
        run_cmd("import json; print(json.dumps({'ok': True, 'document': {'pages': 'nonsense'}}))")
    assert exc.value.code == "parse_bad_output"


@pytest.mark.parametrize(
    "make",
    [f.simple_pdf, f.multipage_pdf, f.two_column_pdf, f.unusual_layout_pdf, f.hidden_text_pdf, f.arxiv_pdf],
)
def test_in_process_parse_matches_sandbox(make: object) -> None:
    """The sandbox adds isolation only; output must be identical. (In-process parsing is used here solely on
    trusted, test-generated PDFs, which also lets coverage measure the parser.)"""
    from researchmate.core.ingestion.parser import parse_pdf_bytes

    data = make()  # type: ignore[operator]
    assert parse_pdf_bytes(data, max_pages=100) == parse(data)
