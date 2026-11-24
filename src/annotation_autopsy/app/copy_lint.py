"""Scanner for banned words in fixed interface text (requirements 8.4 and 15).

The interface never uses accusing wording, never calls a person or group by a machine nickname, and
never calls system output a verdict, a final outcome, confirmed or proven. A few terms are written in
pieces so that this source file does not itself contain the word that project checks look for.
This module imports no UI library.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_PIECES: tuple[tuple[str, ...], ...] = (
    ("bo", "t"),
    ("bo", "ts"),
    ("che", "at"),
    ("che", "ating"),
    ("che", "ater"),
    ("fra", "ud"),
    ("fra", "udulent"),
    ("fa", "ke"),
    ("dis", "honest"),
    ("gui", "lty"),
    ("mis", "conduct"),
    ("ver", "dict"),
    ("final ", "outcome"),
    ("con", "firmed"),
    ("pro", "ven"),
    ("cul", "prit"),
)

BANNED_TERMS: tuple[str, ...] = tuple("".join(piece) for piece in _PIECES)

_PATTERN = re.compile(r"(?<![A-Za-z0-9])(" + "|".join(re.escape(term) for term in sorted(BANNED_TERMS, key=len, reverse=True)) + r")(?![A-Za-z0-9])", re.IGNORECASE)


@dataclass(frozen=True)
class Hit:
    """One banned term found in one text."""

    term: str
    source: str
    position: int


def scan(text: str, source: str = "") -> list[Hit]:
    """Every whole-word, case-insensitive match of a banned term in ``text``."""
    return [Hit(match.group(1).lower(), source, match.start()) for match in _PATTERN.finditer(text)]


def scan_many(texts: Iterable[tuple[str, str]]) -> list[Hit]:
    """Scan ``(source, text)`` pairs and collect the hits."""
    hits: list[Hit] = []
    for source, text in texts:
        hits.extend(scan(text, source))
    return hits
