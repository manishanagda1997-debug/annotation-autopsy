"""Pinned DICES-350 source files: commit, URLs, byte sizes and SHA-256 hashes.

Standard library only, so the downloader can import it without pandas.
"""

from __future__ import annotations

from dataclasses import dataclass

COMMIT: str = "b5596d9edd585361967991a591abc7b11fb1f7a3"
BASE_URL: str = (
    "https://raw.githubusercontent.com/google-research-datasets/dices-dataset/"
    f"{COMMIT}/350/"
)


@dataclass(frozen=True)
class SourceFile:
    """One pinned upstream file and the values it must match."""

    name: str
    url: str
    size: int
    sha256: str


CSV_SOURCE: SourceFile = SourceFile(
    name="diverse_safety_adversarial_dialog_350.csv",
    url=BASE_URL + "diverse_safety_adversarial_dialog_350.csv",
    size=31_143_485,
    sha256="63cb8620eb04e64957f9e45b1f7cb3d079c4eed8e8b28909f46e0b7038ce4301",
)

README_SOURCE: SourceFile = SourceFile(
    name="README.md",
    url=BASE_URL + "README.md",
    size=9_203,
    sha256="0e9d5b8fa1ae3d102a77ca4f773a2551b9c0a56f88f5cf825e5db2d405ebd5f3",
)

ALL_SOURCES: tuple[SourceFile, ...] = (CSV_SOURCE, README_SOURCE)