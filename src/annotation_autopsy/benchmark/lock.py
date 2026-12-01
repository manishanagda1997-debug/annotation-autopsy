"""The lock gate (design Mechanism 2; Req 20, 28.7, 28.8).

``make_lock_record`` runs the commitment chain first, then records the SHA-256 of the labeller's answers, the case
input, the commitment record and its confirmation, with a UTC time from an injected clock. ``verify_lock`` runs the
chain again and compares every recorded hash with the file on disk; only it can build a ``VerifiedLock``, which
the gold-key reader and the agreement checker require. Refusals name the condition and the file role, never a
hash of gold content. This module imports only ``vocab``, ``tools.canonical``, ``commitment``, pydantic and the
standard library.
"""
from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from annotation_autopsy.benchmark.commitment import CommitmentPaths, LockRefused, _utc, verify_commitment
from annotation_autopsy.benchmark.tools.canonical import sha256_file

_HEX64 = r"^[0-9a-f]{64}$"
_TOKEN = object()


class LockRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    kind: Literal["lock_record"]
    round: int = Field(ge=1)
    labeller_answers_sha256: str = Field(pattern=_HEX64)
    case_input_sha256: str = Field(pattern=_HEX64)
    commitment_record_sha256: str = Field(pattern=_HEX64)
    commitment_confirmation_sha256: str = Field(pattern=_HEX64)
    locked_at_utc: str


@dataclass(frozen=True)
class VerifiedLock:
    labeller_answers_sha256: str
    case_input_sha256: str
    commitment_record_sha256: str
    round: int
    gold_key_sha256: str = ""
    _token: object = field(repr=False, compare=False, default=None)

    def __post_init__(self) -> None:
        if self._token is not _TOKEN:
            raise TypeError("a VerifiedLock is built only by verify_lock")


def make_lock_record(round_number: int, answers: Path, commitment: CommitmentPaths, now: Callable[[], datetime]) -> LockRecord:
    verify_commitment(commitment, round_number)
    if not answers.is_file():
        raise LockRefused("answers_missing", answers.name)
    return LockRecord(schema_version=1, kind="lock_record", round=round_number, labeller_answers_sha256=sha256_file(answers),
                      case_input_sha256=sha256_file(commitment.case_input), commitment_record_sha256=sha256_file(commitment.record),
                      commitment_confirmation_sha256=sha256_file(commitment.confirmation),
                      locked_at_utc=_utc(now).strftime("%Y-%m-%dT%H:%M:%SZ"))


def verify_lock(lock_path: Path, answers: Path, commitment: CommitmentPaths, round_number: int) -> VerifiedLock:
    record = verify_commitment(commitment, round_number)
    if not lock_path.is_file():
        raise LockRefused("lock_missing", lock_path.name)
    try:
        lock = LockRecord.model_validate(json.loads(lock_path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValidationError):
        raise LockRefused("lock_unreadable", lock_path.name) from None
    if lock.round != round_number:
        raise LockRefused("lock_unreadable", lock_path.name)
    if not answers.is_file():
        raise LockRefused("answers_missing", answers.name)
    if sha256_file(answers) != lock.labeller_answers_sha256:
        raise LockRefused("answers_differ", answers.name)
    if not commitment.case_input.is_file():
        raise LockRefused("case_input_missing", commitment.case_input.name)
    if sha256_file(commitment.case_input) != lock.case_input_sha256:
        raise LockRefused("case_input_differ", commitment.case_input.name)
    if sha256_file(commitment.record) != lock.commitment_record_sha256:
        raise LockRefused("commitment_record_changed", commitment.record.name)
    if sha256_file(commitment.confirmation) != lock.commitment_confirmation_sha256:
        raise LockRefused("confirmation_mismatch", commitment.confirmation.name)
    return VerifiedLock(lock.labeller_answers_sha256, lock.case_input_sha256, lock.commitment_record_sha256, round_number,
                        record.gold_key_sha256, _TOKEN)
