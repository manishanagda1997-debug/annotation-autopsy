"""Commitment_Record, release check and post-labelling checks (Requirement 4).

The Commitment_Record holds digests only: the SHA-256 of the Items_File, of the blank Answer_Sheet
and of the Guideline, and the Key_Commitment. It never holds Design_Key content or the Nonce.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, StringConstraints

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.study.gitstate import scope_is_committed
from annotation_autopsy.rubric_eval.design_key import key_commitment, read_nonce
from annotation_autopsy.rubric_eval.guideline import read_plan

Sha256Hex = Annotated[str, StringConstraints(pattern=r"^[0-9a-f]{64}$")]
UtcTime = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")]


class CommitmentRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    kind: Literal["rubric_commitment"]
    round: Literal[1]
    items_sha256: Sha256Hex
    answer_sheet_sha256: Sha256Hex
    guideline_sha256: Sha256Hex
    key_commitment: Sha256Hex
    created_at: UtcTime


@dataclass(frozen=True)
class StudyPaths:
    """Public files in the repository and private files in the private dev folder."""

    guideline: Path
    plan: Path
    items: Path
    sheet: Path
    record: Path
    design_key: Path
    nonce: Path


class CommitmentError(ValueError):
    """A digest, a committed file or the Key_Commitment does not match."""


def _sha(path: Path) -> str:
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError as error:
        raise CommitmentError(f"{path.name}: cannot be read ({type(error).__name__})") from error


def record_bytes(record: CommitmentRecord) -> bytes:
    return (json.dumps(record.model_dump(), indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_commitment(paths: StudyPaths, now: datetime | None = None) -> CommitmentRecord:
    """The Commitment_Record for the current files. Reads the Nonce; never generates one."""
    moment = (now or datetime.now(timezone.utc)).replace(microsecond=0)
    return CommitmentRecord(
        kind="rubric_commitment", round=1,
        items_sha256=_sha(paths.items), answer_sheet_sha256=_sha(paths.sheet), guideline_sha256=_sha(paths.guideline),
        key_commitment=key_commitment(paths.design_key.read_bytes(), read_nonce(paths.nonce)),
        created_at=moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
    )


def write_commitment(paths: StudyPaths, record: CommitmentRecord) -> None:
    if paths.record.exists():
        raise CommitmentError(f"{paths.record.name}: a Commitment_Record already exists and is never replaced")
    write_bytes_atomic(paths.record, record_bytes(record))


def read_commitment(path: Path) -> CommitmentRecord:
    try:
        return CommitmentRecord.model_validate_json(path.read_bytes(), strict=True)
    except OSError as error:
        raise CommitmentError(f"{path.name}: cannot be read ({type(error).__name__})") from error


Committed = Callable[[Path], bool]


def git_committed(repo_root: Path) -> Committed:
    """True when a file is tracked and equal to its committed content (local git, read-only)."""
    return lambda path: scope_is_committed(path, repo_root).ok


def _digest_problems(paths: StudyPaths, record: CommitmentRecord) -> list[str]:
    problems = []
    for name, path, expected in (("Guideline", paths.guideline, record.guideline_sha256),
                                 ("Items_File", paths.items, record.items_sha256),
                                 ("blank Answer_Sheet", paths.sheet, record.answer_sheet_sha256)):
        actual = _sha(path)
        if actual != expected:
            problems.append(f"{name} {path.name}: SHA-256 {actual} differs from the Commitment_Record")
    return problems


def release_problems(paths: StudyPaths, committed: Committed) -> list[str]:
    """Requirement 4.3: every check that must pass before the Answer_Sheet is released."""
    record = read_commitment(paths.record)
    problems = _digest_problems(paths, record)
    plan_hash = read_plan(paths.plan).guideline_sha256
    if plan_hash != record.guideline_sha256:
        problems.append(f"plan_v1.json records Guideline SHA-256 {plan_hash}, not the committed digest")
    for path in (paths.record, paths.guideline, paths.plan, paths.items, paths.sheet):
        if not committed(path):
            problems.append(f"{path.name}: not committed, or differs from its committed version")
    return problems


def reveal_problems(paths: StudyPaths, committed: Committed, answer_locked: bool) -> list[str]:
    """Requirement 4.4: the checks after labelling, then the Key_Commitment check of the revealed files."""
    if not answer_locked:
        return ["the Answer_File is not locked, so the Design_Key is not revealed"]
    record = read_commitment(paths.record)
    problems = _digest_problems(paths, record)
    if not committed(paths.record):
        problems.append(f"{paths.record.name}: differs from its committed version")
    actual = key_commitment(paths.design_key.read_bytes(), read_nonce(paths.nonce))
    if actual != record.key_commitment:
        problems.append("the revealed Design_Key and Nonce do not match the Key_Commitment")
    return problems


def problems_text(problems: Sequence[str]) -> str:
    return "; ".join(problems)
