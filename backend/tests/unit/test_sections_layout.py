from researchmate.core.ingestion.layout import order_blocks
from researchmate.core.ingestion.models import ParsedBlock, ParsedDocument, ParsedLine, ParsedPage, PdfMetadata
from researchmate.core.ingestion.sections import classify, detect_sections


def make_doc(lines: list[tuple[str, float, bool]]) -> ParsedDocument:
    """One page; each tuple is (text, font size, bold)."""
    text, parsed, pos = "", [], 0
    for t, size, bold in lines:
        if parsed:
            text += "\n"
            pos += 1
        parsed.append(
            ParsedLine(text=t, size=size, bold=bold, bbox=[0, 0, 1, 1], char_start=pos, char_end=pos + len(t))
        )
        text += t
        pos += len(t)
    page = ParsedPage(
        page_no=1,
        label=None,
        width=595,
        height=842,
        rotation=0,
        char_start=0,
        char_end=len(text),
        has_text_layer=True,
        blocks=[ParsedBlock(bbox=[0, 0, 1, 1], char_start=0, char_end=len(text), lines=parsed)],
    )
    return ParsedDocument(
        parser="t", parser_version="t", metadata=PdfMetadata(page_count=1), pages=[page], full_text=text
    )


BODY = ("This is ordinary body text of a paper that goes on for a while.", 10.0, False)


def test_heuristic_sections_and_hierarchy() -> None:
    doc = make_doc(
        [
            ("Abstract", 10, True),
            BODY,
            ("1 Introduction", 12, True),
            BODY,
            ("3.2 Implementation Details", 11, True),
            BODY,
            ("References", 12, True),
            BODY,
            ("A Additional Results", 12, True),
            BODY,
        ]
    )
    nodes = detect_sections(doc)
    assert [(n.number, n.heading, n.level, n.kind) for n in nodes] == [
        (None, "Abstract", 1, "abstract"),
        ("1", "Introduction", 1, "introduction"),
        ("3.2", "Implementation Details", 2, "impl_details"),
        (None, "References", 1, "references"),
        ("A", "Additional Results", 1, "appendix"),
    ]
    assert nodes[2].parent_ord == 1
    assert nodes[0].char_end == nodes[1].char_start
    assert all(n.source == "heuristic" for n in nodes)


def test_no_false_positive_headings() -> None:
    doc = make_doc(
        [
            BODY,
            ("1 0.52 0.31 0.77", 10, True),  # bold table row
            ("2 We train the model for 100 epochs.", 12, True),  # sentence
            ("3 Method", 10, False),  # not emphasised
            ("A Simple Baseline", 14, True),  # lettered, but not in back matter
            BODY,
        ]
    )
    assert detect_sections(doc) == []


def test_classify() -> None:
    assert classify("Implementation Details") == "impl_details"
    assert classify("Experimental Setup") == "impl_details"
    assert classify("Boundary-Guided Network Architecture") == "method"
    assert classify("Datasets") == "dataset"
    assert classify("Appendix B: Proofs") == "appendix"
    assert classify("Something Else") == "other"


def test_order_single_column_top_to_bottom() -> None:
    blocks = [([72, 300, 500, 320], "c"), ([72, 100, 500, 120], "a"), ([72, 200, 500, 220], "b")]
    assert order_blocks(blocks, 595) == ["a", "b", "c"]


def test_order_two_columns_with_full_width_title() -> None:
    blocks = [
        ([320, 120, 560, 300], "right-top"),
        ([50, 120, 290, 300], "left-top"),
        ([72, 50, 540, 90], "title"),
        ([50, 320, 290, 500], "left-bottom"),
        ([320, 320, 560, 500], "right-bottom"),
    ]
    assert order_blocks(blocks, 612) == ["title", "left-top", "left-bottom", "right-top", "right-bottom"]
