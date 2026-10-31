"""Basic section detection.

Source 1: the PDF outline (bookmarks), when present and resolvable in the text.
Source 2: typographic heuristics: numbered or well-known headings set in a larger or bold font.
Precision is preferred over recall: an undetected heading only merges two sections, but a false heading
splits text in the wrong place.
"""

from __future__ import annotations

import re
import statistics
from dataclasses import dataclass

from researchmate.core.ingestion.models import ParsedDocument, SectionNode

KNOWN_HEADINGS = {
    "abstract": "abstract",
    "introduction": "introduction",
    "related work": "related_work",
    "related works": "related_work",
    "background": "related_work",
    "preliminaries": "method",
    "method": "method",
    "methods": "method",
    "methodology": "method",
    "approach": "method",
    "proposed method": "method",
    "our approach": "method",
    "experiments": "experiments",
    "experiment": "experiments",
    "experimental results": "experiments",
    "experimental setup": "impl_details",
    "experimental settings": "impl_details",
    "implementation details": "impl_details",
    "implementation": "impl_details",
    "training details": "impl_details",
    "results": "experiments",
    "evaluation": "experiments",
    "ablation study": "experiments",
    "ablation studies": "experiments",
    "discussion": "discussion",
    "limitations": "discussion",
    "conclusion": "conclusion",
    "conclusions": "conclusion",
    "conclusion and future work": "conclusion",
    "acknowledgments": "acknowledgments",
    "acknowledgements": "acknowledgments",
    "acknowledgment": "acknowledgments",
    "acknowledgement": "acknowledgments",
    "references": "references",
    "bibliography": "references",
    "appendix": "appendix",
    "appendices": "appendix",
    "supplementary material": "appendix",
    "supplementary materials": "appendix",
}

KIND_KEYWORDS = [
    (
        "impl_details",
        ("implementation", "training detail", "experimental setup", "experimental setting", "setup"),
    ),
    ("experiments", ("experiment", "result", "evaluation", "ablation", "comparison", "benchmark")),
    ("method", ("method", "approach", "framework", "architecture", "model", "network", "module", "proposed")),
    ("related_work", ("related work", "background", "prior work")),
    ("dataset", ("dataset", "data")),
]

NUMBERED = re.compile(r"^(?P<num>\d{1,2}(?:\.\d{1,2}){0,3})\.?\s+(?P<title>[A-Za-z][^\n]{1,100})$")
ROMAN = re.compile(r"^(?P<num>(?:X{0,3})(?:IX|IV|V?I{0,3}))\.\s+(?P<title>[A-Z][^\n]{1,100})$")
LETTERED = re.compile(r"^(?P<num>[A-H](?:\.\d{1,2}){0,2})\.?\s+(?P<title>[A-Z][^\n]{1,100})$")
UNNUMBERED_PREFIX = re.compile(r"^(?:appendix\s+[A-Z]?[.:]?\s*)", re.IGNORECASE)


@dataclass
class _Candidate:
    char_start: int
    heading: str
    number: str | None
    level: int
    kind: str


def classify(title: str) -> str:
    key = title.lower().strip().rstrip(".:")
    if key in KNOWN_HEADINGS:
        return KNOWN_HEADINGS[key]
    if key.startswith(("appendix", "supplementary")):
        return "appendix"
    for kind, words in KIND_KEYWORDS:
        if any(w in key for w in words):
            return kind
    return "other"


def _mostly_letters(title: str) -> bool:
    letters = sum(c.isalpha() for c in title)
    return letters >= 3 and letters >= 0.6 * len(title.replace(" ", ""))


def _body_size(doc: ParsedDocument) -> float:
    sizes: list[float] = []
    for page in doc.pages:
        for block in page.blocks:
            for line in block.lines:
                sizes.extend([round(line.size, 1)] * min(len(line.text), 200))
    return statistics.median(sizes) if sizes else 10.0


def _heuristic_candidates(doc: ParsedDocument) -> list[_Candidate]:
    body = _body_size(doc)
    out: list[_Candidate] = []
    in_back_matter = False
    for page in doc.pages:
        for block in page.blocks:
            for line in block.lines:
                text = line.text.strip()
                if len(text) > 110 or len(text) < 3:
                    continue
                emphasised = line.bold or line.size >= body + 0.9
                if not emphasised:
                    continue
                plain = UNNUMBERED_PREFIX.sub("", text) if text.lower().startswith("appendix") else text
                known = text.lower().rstrip(".:") in KNOWN_HEADINGS or text.lower().startswith("appendix")
                cand: _Candidate | None = None
                if known:
                    kind = classify(text)
                    cand = _Candidate(line.char_start, text, None, 1, kind)
                elif (m := NUMBERED.match(text)) and _mostly_letters(m["title"]) and not text.endswith("."):
                    num = m["num"]
                    cand = _Candidate(
                        line.char_start, m["title"].strip(), num, num.count(".") + 1, classify(m["title"])
                    )
                elif (m := ROMAN.match(text)) and m["num"] and _mostly_letters(m["title"]):
                    cand = _Candidate(line.char_start, m["title"].strip(), m["num"], 1, classify(m["title"]))
                elif in_back_matter and (m := LETTERED.match(text)) and _mostly_letters(m["title"]):
                    num = m["num"]
                    cand = _Candidate(line.char_start, m["title"].strip(), num, num.count(".") + 1, "appendix")
                if cand is None:
                    continue
                if cand.kind in ("references", "appendix"):
                    in_back_matter = True
                if plain != text and cand.number is None:
                    cand.heading = text
                out.append(cand)
    return out


def _toc_candidates(doc: ParsedDocument) -> list[_Candidate]:
    text_lower = doc.full_text.lower()
    out: list[_Candidate] = []
    for entry in doc.metadata.toc:
        page = doc.pages[entry.page - 1]
        m = NUMBERED.match(entry.title) or ROMAN.match(entry.title)
        number = m["num"] if m and m["num"] else None
        title = m["title"].strip() if m and m["num"] else entry.title
        needle = entry.title.lower()
        idx = text_lower.find(needle, page.char_start, page.char_end + 1)
        if idx < 0:
            idx = text_lower.find(title.lower(), page.char_start, page.char_end + 1)
        out.append(_Candidate(idx if idx >= 0 else page.char_start, title, number, entry.level, classify(title)))
    return out


def detect_sections(doc: ParsedDocument) -> list[SectionNode]:
    toc = _toc_candidates(doc)
    cands, source = (toc, "toc") if len(toc) >= 2 else (_heuristic_candidates(doc), "heuristic")
    cands = sorted(cands, key=lambda c: c.char_start)
    if not cands:
        return []

    def page_of(offset: int) -> int:
        for page in doc.pages:
            if offset <= page.char_end:
                return page.page_no
        return doc.pages[-1].page_no

    nodes: list[SectionNode] = []
    stack: list[SectionNode] = []
    end_of_text = len(doc.full_text)
    for i, c in enumerate(cands):
        # a section ends where the next section of the same or higher level starts
        end = end_of_text
        for nxt in cands[i + 1 :]:
            if nxt.level <= c.level:
                end = nxt.char_start
                break
        while stack and stack[-1].level >= c.level:
            stack.pop()
        parent = stack[-1] if stack else None
        kind = c.kind
        if kind == "other" and parent is not None:
            kind = parent.kind
        node = SectionNode(
            heading=c.heading[:300],
            number=c.number,
            level=c.level,
            kind=kind,
            page_start=page_of(c.char_start),
            page_end=page_of(max(c.char_start, end - 1)),
            char_start=c.char_start,
            char_end=end,
            ord=i,
            parent_ord=parent.ord if parent else None,
            source=source,
        )
        nodes.append(node)
        stack.append(node)
    return nodes
