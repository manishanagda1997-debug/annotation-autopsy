"""The author commitment: a hash-only record made with the blank sheet, and the owner's confirmation (design
Mechanism 5; Req 20.9, 28).

``build_commitment`` hashes the raw bytes of the Authoring_File, the Selection_File, the case input and the sheet;
the record holds those four hashes, the SHA-256 of the gold key the build generated from those author files (written
or withheld; a hash only, so the gold key on disk can later be tied to the committed state), the round, the split, the total case count, the tool version and a UTC time
from an injected clock, and nothing else. ``confirm`` checks the owner's values against the record on disk.
``verify_commitment`` runs the chain in the designed order and raises ``LockRefused`` with the named condition and
the file role. This module imports only ``vocab``, ``tools.canonical``, pydantic and the standard library.

The tools cannot see Git. The anchor works only if the owner pushes the record before labelling and checks it
afterwards; the record does not prove what was authored before it was made.
"""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from annotation_autopsy.benchmark.tools.canonical import canonical_json_bytes, sha256_file
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, Split

BENCHMARK_TOOLS_VERSION = "dev-benchmark-tools 1"
_HEX64 = r"^[0-9a-f]{64}$"
_COMMIT_ID = re.compile(r"[0-9a-f]{40}")


class LockRefused(Exception):
    """A named condition of the commitment chain or the lock, and the role of the file it concerns."""

    def __init__(self, reason: str, file: str) -> None:
        self.reason = CheckName(reason)
        try:
            self.file = FileLabel(file)
        except ValueError:
            self.file = FileLabel("input_file")  # a user file name that is not a plain label is not echoed
        super().__init__(f"{self.reason}: {self.file}")


class CommitmentRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    kind: Literal["commitment_record"]
    round: int = Field(ge=1)
    split: Split
    authoring_file_sha256: str = Field(pattern=_HEX64)
    selection_file_sha256: str = Field(pattern=_HEX64)
    case_input_sha256: str = Field(pattern=_HEX64)
    answer_sheet_sha256: str = Field(pattern=_HEX64)
    gold_key_sha256: str = Field(pattern=_HEX64)
    case_count: int = Field(ge=1)
    tool_version: str
    created_at_utc: str


class CommitmentConfirmation(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    kind: Literal["commitment_confirmation"]
    round: int = Field(ge=1)
    split: Split
    commitment_record_sha256: str = Field(pattern=_HEX64)
    pushed_commit_id: str = Field(pattern=r"^[0-9a-f]{40}$")
    confirmed_by: str = Field(min_length=1)
    confirmed_on: str


@dataclass(frozen=True)
class CommitmentPaths:
    record: Path
    confirmation: Path
    answer_sheet: Path
    case_input: Path
    authoring: Path
    selection: Path


def _utc(now: Callable[[], datetime]) -> datetime:
    moment = now()
    if moment.tzinfo is None or moment.utcoffset() is None or moment.utcoffset().total_seconds() != 0:
        raise ValueError("the clock must give UTC times")
    return moment


def commitment_record(round_number: int, split: Split, authoring_sha256: str, selection_sha256: str, case_input_sha256: str,
                      sheet_sha256: str, case_count: int, now: Callable[[], datetime], *, gold_key_sha256: str) -> CommitmentRecord:
    """The record from the four hashes, so the sheet step can build it before writing either file."""
    return CommitmentRecord(schema_version=1, kind="commitment_record", round=round_number, split=split,
                            authoring_file_sha256=authoring_sha256, selection_file_sha256=selection_sha256,
                            case_input_sha256=case_input_sha256, answer_sheet_sha256=sheet_sha256,
                            gold_key_sha256=gold_key_sha256, case_count=case_count, tool_version=BENCHMARK_TOOLS_VERSION,
                            created_at_utc=_utc(now).strftime("%Y-%m-%dT%H:%M:%SZ"))


def build_commitment(round_number: int, split: Split, authoring: Path, selection: Path, case_input: Path, sheet: Path,
                     case_count: int, now: Callable[[], datetime], *, gold_key_sha256: str) -> CommitmentRecord:
    return commitment_record(round_number, split, sha256_file(authoring), sha256_file(selection), sha256_file(case_input),
                             sha256_file(sheet), case_count, now, gold_key_sha256=gold_key_sha256)


def record_bytes(model: BaseModel) -> bytes:
    return canonical_json_bytes(model.model_dump(mode="json"))


def _read(path: Path, model: type[BaseModel], reason: str) -> BaseModel:
    try:
        return model.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError, ValidationError):
        raise LockRefused(reason, path.name) from None


def read_commitment_record(path: Path) -> CommitmentRecord:
    return _read(path, CommitmentRecord, "commitment_missing")  # type: ignore[return-value]


def confirm(record_path: Path, round_number: int, split: Split, pushed_sha256: str, pushed_commit_id: str, confirmed_by: str,
            now: Callable[[], datetime]) -> CommitmentConfirmation:
    """The owner's confirmation, or ``LockRefused("confirmation_mismatch")`` with nothing to write."""
    if not record_path.is_file():
        raise LockRefused("confirmation_mismatch", record_path.name)
    record = read_commitment_record(record_path) if record_path.is_file() else None
    ok = (record is not None and record.round == round_number and record.split == split
          and pushed_sha256 == sha256_file(record_path) and _COMMIT_ID.fullmatch(pushed_commit_id) is not None
          and bool(confirmed_by.strip()) and "\n" not in confirmed_by and "\r" not in confirmed_by)
    if not ok:
        raise LockRefused("confirmation_mismatch", record_path.name)
    return CommitmentConfirmation(schema_version=1, kind="commitment_confirmation", round=round_number, split=split,
                                  commitment_record_sha256=pushed_sha256, pushed_commit_id=pushed_commit_id,
                                  confirmed_by=confirmed_by.strip(), confirmed_on=_utc(now).date().isoformat())


def _hash_or_none(path: Path) -> str | None:
    return sha256_file(path) if path.is_file() else None


def verify_commitment(paths: CommitmentPaths, round_number: int, split: Split | None = None) -> CommitmentRecord:
    """The commitment chain, first failure wins (design Mechanism 5, "The commitment chain")."""
    record = read_commitment_record(paths.record) if paths.record.is_file() else None
    if record is None or record.round != round_number or (split is not None and record.split != split):
        raise LockRefused("commitment_missing", paths.record.name)
    confirmation = _read(paths.confirmation, CommitmentConfirmation, "confirmation_missing") if paths.confirmation.is_file() else None
    if confirmation is None:
        raise LockRefused("confirmation_missing", paths.confirmation.name)
    assert isinstance(confirmation, CommitmentConfirmation)
    if (confirmation.round, confirmation.split) != (record.round, record.split):
        raise LockRefused("confirmation_mismatch", paths.confirmation.name)
    if sha256_file(paths.record) != confirmation.commitment_record_sha256:
        raise LockRefused("commitment_record_changed", paths.record.name)
    for path, recorded, reason in ((paths.authoring, record.authoring_file_sha256, "authoring_file_changed"),
                                   (paths.selection, record.selection_file_sha256, "selection_file_changed"),
                                   (paths.case_input, record.case_input_sha256, "case_input_differ"),
                                   (paths.answer_sheet, record.answer_sheet_sha256, "answer_sheet_changed")):
        if _hash_or_none(path) != recorded:
            raise LockRefused(reason, path.name)
    return record
