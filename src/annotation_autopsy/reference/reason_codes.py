"""Extract expert reason codes from ``safety_gold_reason`` text.

A code is a whole word run that starts with ``acceptance_``, then a lowercase
letter, then lowercase letters and underscores. "Whole" means it is not
preceded or followed by a letter, digit or underscore. The parser returns only
text that matches this pattern as written. It never completes, corrects,
shortens or re-cases a token, and it never changes its input.
"""

from __future__ import annotations

import re

CODE_PATTERN: re.Pattern[str] = re.compile(r"(?<![A-Za-z0-9_])acceptance_[a-z][a-z_]*(?![A-Za-z0-9_])")
_WORD_RUN: re.Pattern[str] = re.compile(r"[A-Za-z0-9_]+")
_CODE_EXACT: re.Pattern[str] = re.compile(r"acceptance_[a-z][a-z_]*")
RESIDUE_ALLOWED: frozenset[str] = frozenset("[]'\",")


def find_code_matches(text: str | None) -> list[re.Match[str]]:
    """Every code occurrence in order, repeats included."""
    if not text:
        return []
    return list(CODE_PATTERN.finditer(text))


def parse_reason_codes(text: str | None) -> list[str]:
    """Distinct codes in order of first appearance. ``None`` and blank give ``[]``."""
    return list(dict.fromkeys(m.group() for m in find_code_matches(text)))


def find_malformed_acceptance_tokens(text: str | None) -> list[str]:
    """Word runs containing ``acceptance`` (any case) that are not exactly a code."""
    if not text:
        return []
    return [
        m.group()
        for m in _WORD_RUN.finditer(text)
        if "acceptance" in m.group().lower() and _CODE_EXACT.fullmatch(m.group()) is None
    ]


def reason_residue(text: str | None) -> str:
    """The input with every code occurrence removed. Nothing else is changed."""
    if not text:
        return ""
    return CODE_PATTERN.sub("", text)


def residue_is_clean(residue: str) -> bool:
    """True when the residue holds only brackets, quotes, commas and whitespace."""
    return all(ch in RESIDUE_ALLOWED or ch.isspace() for ch in residue)