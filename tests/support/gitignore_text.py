"""Pure matching of a repository path against ``.gitignore`` lines (task 5.15). No git call.

Supported: exact lines and a ``*`` that stands for part of one path segment. Comments and blank
lines are skipped. Negation, ``**``, ``?`` and character classes are not supported.
"""
from __future__ import annotations

from collections.abc import Iterable
from fnmatch import fnmatchcase


def _active_patterns(lines: Iterable[str]) -> list[str]:
    result: list[str] = []
    for raw in lines:
        line = raw.strip()
        if line and not line.startswith("#"):
            result.append(line)
    return result


def gitignore_covers(lines: Iterable[str], path: str) -> bool:
    """True when ``path`` (slash-separated, relative) matches a line segment by segment."""
    path_parts = path.strip("/").split("/")
    for pattern in _active_patterns(lines):
        if pattern.startswith("!") or "**" in pattern:
            continue
        pattern_parts = pattern.strip("/").split("/")
        if len(pattern_parts) != len(path_parts):
            continue
        if all(fnmatchcase(part, pat) for part, pat in zip(path_parts, pattern_parts)):
            return True
    return False
