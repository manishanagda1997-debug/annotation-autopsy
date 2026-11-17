"""Check the CSV header line before any data row is loaded.

pandas renames duplicate column names (``x``, ``x.1``), which would hide them,
so the header is read and compared on its own first. A leading byte-order mark
is not stripped: it becomes part of the first name and makes the check fail.
"""

from __future__ import annotations

import csv
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class HeaderProblems:
    duplicates: tuple[str, ...]
    missing: tuple[str, ...]
    unexpected: tuple[str, ...]
    no_header: bool

    @property
    def ok(self) -> bool:
        return not (self.duplicates or self.missing or self.unexpected or self.no_header)

    def describe(self) -> str:
        if self.no_header:
            return "no header was found"
        parts = []
        if self.duplicates:
            parts.append("duplicate columns: " + ", ".join(self.duplicates))
        if self.missing:
            parts.append("missing columns: " + ", ".join(self.missing))
        if self.unexpected:
            parts.append("unexpected columns: " + ", ".join(repr(n) for n in self.unexpected))
        return "; ".join(parts)


class HeaderError(Exception):
    """The header failed the check. ``problems`` holds every problem found."""

    def __init__(self, path: Path, problems: HeaderProblems) -> None:
        super().__init__(f"{path}: header check failed: {problems.describe()}")
        self.problems = problems


def read_header_line(path: Path) -> list[str]:
    """Parse only the first line of ``path`` (binary read, UTF-8, BOM kept)."""
    with path.open("rb") as handle:
        raw = handle.readline()
    if raw.endswith(b"\n"):
        raw = raw[:-1]
    if raw.endswith(b"\r"):
        raw = raw[:-1]
    text = raw.decode("utf-8")
    if text == "":
        return []
    return next(csv.reader([text]))


def _unique_in_order(items: Sequence[str]) -> tuple[str, ...]:
    return tuple(dict.fromkeys(items))


def compare_header(header: Sequence[str], expected: Sequence[str]) -> HeaderProblems:
    """Exact-match comparison, order ignored. Pure."""
    if len(header) == 0:
        return HeaderProblems((), tuple(expected), (), True)
    counts = Counter(header)
    expected_set = set(expected)
    header_set = set(header)
    return HeaderProblems(
        duplicates=_unique_in_order([n for n in header if counts[n] > 1]),
        missing=tuple(n for n in expected if n not in header_set),
        unexpected=_unique_in_order([n for n in header if n not in expected_set]),
        no_header=False,
    )


def check_header(path: Path, expected: Sequence[str]) -> list[str]:
    """Return the header if it passes, else raise ``HeaderError`` with all problems."""
    header = read_header_line(path)
    problems = compare_header(header, expected)
    if not problems.ok:
        raise HeaderError(path, problems)
    return header