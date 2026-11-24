"""Decision files: exact-byte hash, reader, classification, current decision and new-file-only writer (design 5.7).

Rules kept here:
- The dossier hash is SHA-256 over the exact bytes the provider returned, never over re-serialised JSON.
- A file matches the dossier on screen only when its ``dossier_id`` and ``dossier_sha256`` both match.
  A file with the same ``dossier_id`` and another hash is kept and listed as not applying.
- The current decision is the matching file with the latest ``recorded_at`` stored in the file. File times,
  file names and folder order are never used. Equal latest times with different decisions are ambiguous.
- Files are created with exclusive create. This module has no function that deletes, edits, renames or
  overwrites a decision file.

This module imports no UI library.
"""

from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from annotation_autopsy.app.decision_summary import AmbiguousDecision, CurrentDecision, DecisionRecord, DecisionSummary, InvalidEntry, NotApplyingEntry
from annotation_autopsy.app.import_result import ImportResult
from annotation_autopsy.app.provider import DossierProvider
from annotation_autopsy.report.constructed_samples import serialise
from annotation_autopsy.report.decision_format import FIRST_VERSION, FORMAT_ID
from annotation_autopsy.report.decision_validate import validate_decision_bytes
from annotation_autopsy.report.validation_common import Issue

DECISION_SUFFIX = ".decision.json"

Clock = Callable[[], datetime]
IdFactory = Callable[[], str]


def sha256_of_bytes(data: bytes) -> str:
    """SHA-256 of ``data`` exactly as given, lowercase hex."""
    return hashlib.sha256(data).hexdigest()


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_decision_id() -> str:
    return f"DEC-{uuid.uuid4().hex}"


def format_recorded_at(moment: datetime) -> str:
    """UTC, whole seconds, trailing Z. A naive datetime is refused."""
    if moment.tzinfo is None:
        raise ValueError("the clock must return an aware datetime")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---------------------------------------------------------------- reading and classifying


@dataclass(frozen=True)
class Classified:
    matching: tuple[DecisionRecord, ...]
    not_applying: tuple[NotApplyingEntry, ...]
    invalid: tuple[InvalidEntry, ...]
    ignored: int


def _claimed_dossier_id(data: bytes) -> str | None:
    """The ``dossier_id`` an invalid file names, when it can still be read. Used only to skip other dossiers' files."""
    try:
        value = json.loads(data.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return None
    return value.get("dossier_id") if isinstance(value, dict) and isinstance(value.get("dossier_id"), str) else None


def classify_files(files: Iterable[tuple[str, bytes]], dossier_id: str, dossier_sha256: str) -> Classified:
    """Classify ``(file name, bytes)`` pairs for one dossier. Order of the input does not matter."""
    matching: list[DecisionRecord] = []
    not_applying: list[NotApplyingEntry] = []
    invalid: list[InvalidEntry] = []
    ignored = 0
    for name, data in files:
        result = validate_decision_bytes(data)
        if not result.ok or result.decision is None:
            claimed = _claimed_dossier_id(data)
            if claimed is not None and claimed != dossier_id:
                ignored += 1
                continue
            errors = [i for i in result.issues if i.severity == "error"]
            invalid.append(InvalidEntry(name, errors[0].message if errors else "The decision file cannot be read.", tuple(i.code for i in errors)))
            continue
        d = result.decision
        if d.dossier_id != dossier_id:
            ignored += 1
        elif d.dossier_sha256 != dossier_sha256:
            not_applying.append(NotApplyingEntry(d.decision_id, name, d.recorded_at))
        else:
            matching.append(DecisionRecord(d.decision_id, name, d.decision, d.recorded_at, d.decided_by_role, d.rationale))
    return Classified(
        tuple(sorted(matching, key=lambda r: (r.recorded_at, r.decision_id))),
        tuple(sorted(not_applying, key=lambda n: (n.recorded_at, n.decision_id), reverse=True)),
        tuple(sorted(invalid, key=lambda i: i.file_name)),
        ignored,
    )


def read_decision_files(folder: Path) -> list[tuple[str, bytes]]:
    """Every ``*.decision.json`` file of ``folder``, each read once as bytes. A missing folder holds no files."""
    if not folder.is_dir():
        return []
    return [(path.name, path.read_bytes()) for path in sorted(folder.iterdir()) if path.is_file() and path.name.endswith(DECISION_SUFFIX)]


def scan_decisions(folder: Path, dossier_id: str, dossier_sha256: str) -> Classified:
    """Read and classify the decision files of ``folder``. Nothing is written, renamed or deleted."""
    return classify_files(read_decision_files(folder), dossier_id, dossier_sha256)


def current_decision(matching: Iterable[DecisionRecord]) -> tuple[CurrentDecision | AmbiguousDecision | None, tuple[DecisionRecord, ...]]:
    """The current (or ambiguous) decision and the history, newest first. Only ``recorded_at`` decides."""
    records = sorted(matching, key=lambda r: (r.recorded_at, r.decision_id))
    if not records:
        return None, ()
    latest = records[-1].recorded_at
    tied = tuple(r for r in records if r.recorded_at == latest)
    history = tuple(sorted((r for r in records if r.recorded_at != latest), key=lambda r: (r.recorded_at, r.decision_id), reverse=True))
    if len({r.decision for r in tied}) > 1:
        return AmbiguousDecision(latest, tied), history
    return CurrentDecision(tied[0], tied if len(tied) > 1 else ()), history


def summarise(classified: Classified) -> DecisionSummary:
    state, history = current_decision(classified.matching)
    return DecisionSummary(
        current=state if isinstance(state, CurrentDecision) else None,
        ambiguous=state if isinstance(state, AmbiguousDecision) else None,
        history=history,
        not_applying=classified.not_applying,
        invalid=classified.invalid,
    )


# ---------------------------------------------------------------- writing


class DecisionWriteError(Exception):
    """The decision file was not written."""


def decision_file_name(decision_id: str) -> str:
    return f"{decision_id}{DECISION_SUFFIX}"


def write_decision(folder: Path, content: dict[str, Any]) -> Path:
    """Create a new decision file. An existing file is never replaced; the content must pass rules DS1 to DS8."""
    data = serialise(content)
    result = validate_decision_bytes(data)
    if not result.ok or result.decision is None:
        raise DecisionWriteError("; ".join(i.message for i in result.issues))
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / decision_file_name(result.decision.decision_id)
    try:
        with open(path, "xb") as handle:  # exclusive create: fails if the file exists
            handle.write(data)
    except FileExistsError as error:
        raise DecisionWriteError(f"a decision file named {path.name} already exists and is left unchanged") from error
    return path


@dataclass(frozen=True)
class Recorded:
    path: Path
    decision_id: str
    dossier_sha256: str


@dataclass(frozen=True)
class DossierChanged:
    """E7: the dossier bytes differ from those on screen. Nothing was written."""

    error_view: str = "E7"


@dataclass(frozen=True)
class DecisionRefused:
    """The submitted values break the decision file rules. Nothing was written."""

    issues: tuple[Issue, ...]


def record_decision(
    provider: DossierProvider,
    import_result: ImportResult,
    task_id: str,
    annotation_id: str | None,
    shown_sha256: str,
    decision: str,
    role: str,
    rationale: str | None,
    folder: Path,
    *,
    clock: Clock = utc_now,
    id_factory: IdFactory = new_decision_id,
) -> Recorded | DossierChanged | DecisionRefused:
    """Record a person's decision on the dossier shown, as a new file.

    The dossier bytes are obtained again and hashed. When the hash differs from the one shown, nothing is
    written. The recommended action is not an input here: only an explicit decision is recorded.
    """
    data = provider.get_dossier(import_result, task_id, annotation_id)
    sha = sha256_of_bytes(data)
    if sha != shown_sha256:
        return DossierChanged()
    dossier = json.loads(data.decode("utf-8"))  # the bytes equal the validated dossier on screen
    content: dict[str, Any] = {
        "format_id": FORMAT_ID,
        "decision_format_version": FIRST_VERSION,
        "decision_id": id_factory(),
        "dossier_id": dossier["dossier_id"],
        "dossier_sha256": sha,
        "decision": decision,
        "recorded_at": format_recorded_at(clock()),
        "decided_by_role": role,
        "rationale": rationale if rationale else None,
        "data_provenance": dossier["data_provenance"],
    }
    check = validate_decision_bytes(serialise(content))
    if not check.ok:
        return DecisionRefused(check.issues)
    path = write_decision(folder, content)
    return Recorded(path, content["decision_id"], sha)
