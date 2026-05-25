"""Deterministic citation post-processors.

Fixes citation formatting, space normalization, and optional unwanted-citation
removal. Run on the raw synthesis buffer *before* the format-pass LLM call so
the formatter never sees broken citation syntax (`[src_1]`, `(src_1)`, `<src_1>`,
bare `src_1`, or invisible Unicode chars).

Pure functions: no LLM, no I/O.
"""

from __future__ import annotations

import re

_INVISIBLE_CHARS = "​‌‍‎‏ ﻿"
_INVISIBLE_TRANS = str.maketrans("", "", _INVISIBLE_CHARS)
_PROBLEMATIC_SPACES = re.compile(r"[  -‏  ⁠]")

_PAT_ANGLE = re.compile(r"<\s*src_(\d+)\s*>", re.IGNORECASE)
_PAT_BRACKET = re.compile(r"(?<!citations=\{)\[\s*src_(\d+)\s*\]", re.IGNORECASE)
_PAT_PAREN = re.compile(r"\(\s*src_(\d+)\s*\)", re.IGNORECASE)
_PAT_BARE = re.compile(
    r'(?<!")(?<!id=")(?<!citations=\{")src_(\d+)(?!")(?!\s*/>)',
    re.IGNORECASE,
)


def fix_citation_formatting(content: str) -> str:
    """Rewrite malformed citation tokens to canonical `<Citation id="src_N" />`.

    Handles `<src_N>`, `[src_N]`, `(src_N)`, and bare `src_N`. Strips
    invisible Unicode chars first so they don't break the patterns.
    Valid `<Citation .../>` and `<CitationGroup .../>` blocks are left
    untouched (negative lookbehinds guard against double-wrapping).
    """
    content = content.translate(_INVISIBLE_TRANS)
    content = _PAT_ANGLE.sub(r'<Citation id="src_\1" />', content)
    content = _PAT_BRACKET.sub(r'<Citation id="src_\1" />', content)
    content = _PAT_PAREN.sub(r'<Citation id="src_\1" />', content)
    content = _PAT_BARE.sub(r'<Citation id="src_\1" />', content)
    return content


def fix_space_formatting(content: str) -> str:
    """Normalize problematic Unicode whitespace to ASCII space.

    Runs after `fix_citation_formatting`. Targets NBSP, narrow NBSP,
    zero-width spaces, word joiner, etc.
    """
    return _PROBLEMATIC_SPACES.sub(" ", content)


_CITATION_TAG = re.compile(r"<Citation\b[^>]*?/>", re.DOTALL | re.IGNORECASE)
_CITATION_GROUP_TAG = re.compile(r"<CitationGroup\b[^>]*?/>", re.DOTALL | re.IGNORECASE)
_LEFTOVER_BRACKETED_SRC = re.compile(
    r"[\[(<]\s*src_\d+\s*[\])>]", re.IGNORECASE
)
_LEFTOVER_BARE_SRC = re.compile(r"\bsrc_\d+\b", re.IGNORECASE)
_SPACE_BEFORE_PUNCT = re.compile(r"\s+(?=[.,;:!?])")
_MULTI_SPACE = re.compile(r" {2,}")


def strip_citations(content: str) -> str:
    """Remove all citation markup from the response.

    Strips `<Citation .../>` (single + adhoc-link forms), `<CitationGroup .../>`,
    and any leftover `[src_N]` / `(src_N)` / `<src_N>` / bare `src_N` tokens.
    Cleans up the whitespace artifacts (double spaces, space-before-punctuation)
    that removal leaves behind.
    """
    content = content.translate(_INVISIBLE_TRANS)
    content = _CITATION_TAG.sub("", content)
    content = _CITATION_GROUP_TAG.sub("", content)
    content = _LEFTOVER_BRACKETED_SRC.sub("", content)
    content = _LEFTOVER_BARE_SRC.sub("", content)
    content = _SPACE_BEFORE_PUNCT.sub("", content)
    content = _MULTI_SPACE.sub(" ", content)
    return content


