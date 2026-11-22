"""Identity of one study-dataset validation run: Raw_File hashes, project revision, UTC time.

Standard library plus the DICES identity helpers (``read_revision``, ``format_utc``,
``utc_now``, ``tracked_changes``, ``make_git_runner``), which are reused unchanged.
The identity holds names, sizes and SHA-256 values only, never file content.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from annotation_autopsy.ingest.evidence import EvidenceError
from annotation_autopsy.ingest.identity import (
    GitRunner,
    format_utc,
    make_git_runner,
    read_revision,
    tracked_changes,
    utc_now,
)
from annotation_autopsy.ingest.study.docs import PinEntry

_CHUNK = 1024 * 1024

__all__ = [
    "GitRunner",
    "RawFileIdentity",
    "StudyIdentity",
    "collect_study_identity",
    "input_problems_study",
    "make_git_runner",
    "tracked_changes",
]


@dataclass(frozen=True)
class RawFileIdentity:
    path: str
    size: int
    sha256: str


@dataclass(frozen=True)
class StudyIdentity:
    dataset_id: str
    revision: str
    files: tuple[RawFileIdentity, ...]
    validated_at_utc: str
    project_revision: str


def _inside(raw_root: Path, relative: str) -> Path:
    target = (raw_root / relative).resolve()
    try:
        target.relative_to(raw_root.resolve())
    except ValueError as exc:
        raise EvidenceError(f"Raw_File path {ascii(relative)} is outside the raw folder") from exc
    return target


def _size_and_sha(path: Path) -> tuple[int, str]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(_CHUNK), b""):
            digest.update(chunk)
            size += len(chunk)
    return size, digest.hexdigest()


def _hash_entry(raw_root: Path, entry: PinEntry) -> RawFileIdentity:
    target = _inside(raw_root, entry.path)
    if not target.is_file():
        raise EvidenceError(f"Raw_File {ascii(entry.path)} is missing")
    size, sha = _size_and_sha(target)
    return RawFileIdentity(entry.path, size, sha)


def collect_study_identity(
    dataset_id: str,
    revision: str,
    entries: Sequence[PinEntry],
    raw_root: Path,
    git: GitRunner,
    now: Callable[[], datetime] = utc_now,
) -> StudyIdentity:
    """Hash every pinned Raw_File from its bytes and read the project revision."""
    files = tuple(_hash_entry(raw_root, e) for e in entries)
    return StudyIdentity(dataset_id, revision, files, format_utc(now()), read_revision(git))


def input_problems_study(identity: StudyIdentity, entries: Sequence[PinEntry]) -> list[str]:
    """Why the hashed files are not the pinned Raw_Files. Empty when they are."""
    observed = {f.path: f for f in identity.files}
    problems: list[str] = []
    for entry in entries:
        found = observed.get(entry.path)
        if found is None:
            problems.append(f"Raw_File {ascii(entry.path)} was not hashed")
            continue
        if found.size != entry.size:
            problems.append(f"Raw_File {ascii(entry.path)} size {found.size} differs from the pinned {entry.size}")
        if found.sha256 != entry.sha256:
            problems.append(f"Raw_File {ascii(entry.path)} SHA-256 differs from the pinned value")
    pinned = {e.path for e in entries}
    problems.extend(f"Raw_File {ascii(p)} is not in the pin file" for p in observed if p not in pinned)
    if identity.revision != (entries[0].revision if entries else identity.revision):
        problems.append("the dataset revision differs from the pinned revision")
    return problems
