"""Scan for the protected held-out folder name, without writing the name whole (dev-benchmark-tools task 6.1).

The name is built from pieces here, so this file does not hold it. ``offending_paths`` reads each file as UTF-8
with undecodable bytes ignored (a binary file does not stop the scan), compares in lower case, and returns the
offending paths only, never the matching text. ``offending_labels`` does the same for captured texts such as a
script's standard output, keyed by a label.
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path

_PIECES: tuple[tuple[str, ...], ...] = (("autopsy", "-held", "out"),)


def protected_names() -> tuple[str, ...]:
    """Every protected name, assembled at run time, lower case."""
    return tuple("".join(pieces).lower() for pieces in _PIECES)


def text_names_protected(text: str) -> bool:
    lowered = text.lower()
    return any(name in lowered for name in protected_names())


def offending_paths(paths: Iterable[Path]) -> list[Path]:
    """The files among ``paths`` that contain a protected name. Folders and missing paths are skipped."""
    found: list[Path] = []
    for path in paths:
        if path.is_file() and text_names_protected(path.read_bytes().decode("utf-8", errors="ignore")):
            found.append(path)
    return found


def offending_labels(texts: Mapping[str, str]) -> list[str]:
    """The labels of the captured texts that contain a protected name."""
    return [label for label, text in texts.items() if text_names_protected(text)]


def files_under(folder: Path) -> list[Path]:
    """Every file below ``folder``, or none when it does not exist."""
    return sorted(p for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
