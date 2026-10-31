"""Text normalisation shared by the parser and the (later) quote verifier."""

from __future__ import annotations

import re
import unicodedata

_CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f​-‏  ﻿]")
_SPACES = re.compile(r"[ \t ]+")


def normalize_line(text: str) -> str:
    """NFKC (splits ligatures such as U+FB01 into 'fi'), drop control/zero-width chars, collapse spaces."""
    text = unicodedata.normalize("NFKC", text)
    text = _CONTROL.sub("", text)
    return _SPACES.sub(" ", text).strip()


def joins_hyphenated(prev_line: str, next_line: str) -> bool:
    """True when prev ends with a word-break hyphen and next continues the word in lowercase."""
    return (
        len(prev_line) >= 2
        and prev_line.endswith("-")
        and prev_line[-2].isalpha()
        and bool(next_line)
        and next_line[0].islower()
    )
