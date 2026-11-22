"""Generation guard (local git, read-only).

``guarded_changes`` runs ``git status --porcelain=v1 -z --untracked-files=all`` through an
injected runner and returns the changed paths that block a generator. Ignored files are
omitted by git and ignored here. A path is guarded when it is under ``src/annotation_autopsy/``
or ``scripts/``, is ``requirements.txt``, ``requirements-lock.txt`` or ``.gitattributes``, is
under ``data/study_datasets/<dataset_id>/`` of the dataset being processed, or is the plan file
or one of ``extra_files``. Every status counts. The only exemption is a generation record at its
exact path (``is_record_path``) with status ``??``, ``A ``, ``AM``, `` M``, ``M `` or ``MM``.

The guard fails closed: if git cannot run or prints something that is not text, ``GuardError``
is raised. The DICES builder passes ``dataset_id=None``, so no exemption applies to it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.identity import GitRunner
from annotation_autopsy.ingest.study.paths import RECORD_FILE_NAMES, check_plan_version

STATUS_ARGS: tuple[str, ...] = ("status", "--porcelain=v1", "-z", "--untracked-files=all")
GUARDED_PREFIXES: tuple[str, ...] = ("src/annotation_autopsy/", "scripts/")
GUARDED_FILES: frozenset[str] = frozenset({"requirements.txt", "requirements-lock.txt", ".gitattributes"})
RECORD_EXEMPT_STATUSES: frozenset[str] = frozenset({"??", "A ", "AM", " M", "M ", "MM"})
IGNORED_STATUS = "!!"
REASON_GIT_FAILED = "git status could not be read, so generation is refused"


@dataclass(frozen=True)
class GuardSpec:
    dataset_id: str | None
    plan_file: str | None = None
    extra_files: tuple[str, ...] = ()


class GuardError(Exception):
    """Generation is refused. ``paths`` lists the guarded paths (empty if git failed)."""

    def __init__(self, message: str, paths: Sequence[str] = ()) -> None:
        super().__init__(message)
        self.paths: list[str] = list(paths)


def _normalise(path: str) -> str:
    cleaned = path.replace("\\", "/")
    while cleaned.startswith("./"):
        cleaned = cleaned[2:]
    return cleaned


def parse_porcelain_z(raw: str) -> list[tuple[str, str]]:
    """Parse ``-z`` status text into ``(XY, path)`` pairs; a rename or copy gives both paths."""
    fields = raw.split("\0")
    entries: list[tuple[str, str]] = []
    index = 0
    while index < len(fields):
        field = fields[index]
        index += 1
        if len(field) < 4 or field[2] != " ":
            continue
        status, path = field[:2], field[3:]
        entries.append((status, path))
        if ("R" in status or "C" in status) and index < len(fields) and fields[index]:
            entries.append((status, fields[index]))
            index += 1
    return entries


def is_record_path(path: str, dataset_id: str) -> bool:
    """True only for the exact Generation_Record_Path of ``dataset_id`` (nothing deeper)."""
    parts = _normalise(path).split("/")
    if len(parts) != 6 or parts[:2] != ["data", "study_datasets"]:
        return False
    if parts[2] != dataset_id or parts[3] != "plans" or parts[5] not in RECORD_FILE_NAMES:
        return False
    try:
        check_plan_version(parts[4])
    except ValueError:
        return False
    return True


def _is_guarded(path: str, spec: GuardSpec, extras: frozenset[str]) -> bool:
    if path.startswith(GUARDED_PREFIXES) or path in GUARDED_FILES or path in extras:
        return True
    return spec.dataset_id is not None and path.startswith(f"data/study_datasets/{spec.dataset_id}/")


def _read_status(git: GitRunner) -> str:
    try:
        raw = git(STATUS_ARGS)
    except Exception:
        raise GuardError(REASON_GIT_FAILED) from None
    if not isinstance(raw, str):
        raise GuardError(REASON_GIT_FAILED)
    return raw


def guarded_changes(git: GitRunner, spec: GuardSpec) -> list[str]:
    """Return the guarded changed paths (``/``-separated, in git order, no duplicates)."""
    extras = frozenset(
        _normalise(p) for p in (spec.plan_file, *spec.extra_files) if p
    )
    result: list[str] = []
    for status, raw_path in parse_porcelain_z(_read_status(git)):
        path = _normalise(raw_path)
        if status == IGNORED_STATUS or not _is_guarded(path, spec, extras):
            continue
        exempt = spec.dataset_id is not None and is_record_path(path, spec.dataset_id)
        if exempt and status in RECORD_EXEMPT_STATUSES:
            continue
        if path not in result:
            result.append(path)
    return result


def existing_paths(paths: Sequence[Path]) -> list[Path]:
    """Return the paths that exist. Uses ``Path.exists`` only and never opens a file."""
    return [path for path in paths if path.exists()]
