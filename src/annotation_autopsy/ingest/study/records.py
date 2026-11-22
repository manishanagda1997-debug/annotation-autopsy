"""Study-dataset generation records: Hash_Record, Split_Generation_Record, Sample_Generation_Record.

A record is metadata about generated files: file names, SHA-256 values, the seed, the plan
version and plan SHA-256, the Generation_Base_Revision and the generation time in UTC. It holds
no worker ID and no row content. Its shape extends the DICES split record
(``schema_version``, ``generation_base_revision``, ``generated_at_utc``, ``entries``).

``write_record`` renders and writes a record atomically. ``read_record`` parses one. By design
(D10, R12.24) ``read_record`` is called only from ``generation.verify_generation`` and
``splitting_input.verify_worker_count_file``; no generator reads a record to decide a result.
Record file names are defined in ``paths.py`` and used here only through ``RECORD_FILE_NAMES``.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.study.guard import existing_paths
from annotation_autopsy.ingest.study.paths import RECORD_FILE_NAMES, check_plan_version

SCHEMA_VERSION: int = 1
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
_REVISION_RE = re.compile(r"^[0-9a-f]{40}$")

__all__ = [
    "RecordEntry",
    "GenerationRecord",
    "RecordError",
    "existing_paths",
    "record_bytes",
    "write_record",
    "read_record",
]


class RecordError(Exception):
    """A generation record is malformed or cannot be written."""


@dataclass(frozen=True)
class RecordEntry:
    """One covered data file: plain file name, SHA-256 of its bytes, and the seed used."""

    file: str
    sha256: str
    seed: int


@dataclass(frozen=True)
class GenerationRecord:
    dataset_id: str | None
    plan_version: str | None
    plan_sha256: str | None
    generation_base_revision: str
    generated_at_utc: str
    entries: tuple[RecordEntry, ...]

    def entry_for(self, file_name: str) -> RecordEntry | None:
        return next((e for e in self.entries if e.file == file_name), None)


def _check_entry(entry: RecordEntry) -> None:
    if not entry.file or "/" in entry.file or "\\" in entry.file or entry.file in (".", ".."):
        raise RecordError(f"record entry file {entry.file!r} must be a plain file name")
    if not _SHA256_RE.match(entry.sha256):
        raise RecordError(f"record entry {entry.file!r} has no valid SHA-256")
    if isinstance(entry.seed, bool) or not isinstance(entry.seed, int):
        raise RecordError(f"record entry {entry.file!r} has no integer seed")


def _check_record(record: GenerationRecord) -> None:
    if not record.entries:
        raise RecordError("a generation record lists at least one file")
    names = [e.file for e in record.entries]
    if len(set(names)) != len(names):
        raise RecordError("a generation record lists each file once")
    for entry in record.entries:
        _check_entry(entry)
    if not _REVISION_RE.match(record.generation_base_revision):
        raise RecordError("the Generation_Base_Revision is not a 40-character hex revision")
    if not record.generated_at_utc:
        raise RecordError("the generation time is missing")


def record_bytes(record: GenerationRecord) -> bytes:
    """Render the record as UTF-8 JSON, LF line endings, one trailing newline."""
    _check_record(record)
    if not (record.dataset_id and record.plan_version and record.plan_sha256):
        raise RecordError("a written record names its dataset, plan version and plan SHA-256")
    check_plan_version(record.plan_version)
    if not _SHA256_RE.match(record.plan_sha256):
        raise RecordError("the plan SHA-256 is not valid")
    payload = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": record.dataset_id,
        "plan_version": record.plan_version,
        "plan_sha256": record.plan_sha256,
        "generation_base_revision": record.generation_base_revision,
        "generated_at_utc": record.generated_at_utc,
        "entries": [{"file": e.file, "sha256": e.sha256, "seed": e.seed} for e in record.entries],
    }
    return (json.dumps(payload, indent=2) + "\n").encode("utf-8")


def write_record(path: Path, record: GenerationRecord) -> None:
    """Write the record atomically to ``path``, whose name must be a generation record name."""
    if path.name not in RECORD_FILE_NAMES:
        raise RecordError(f"{path.name!r} is not a generation record file name")
    data = record_bytes(record)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(path, data)


def _text(payload: dict[str, object], key: str) -> str | None:
    value = payload.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise RecordError(f"record field {key!r} is not text")
    return value


def _entries(payload: dict[str, object]) -> tuple[RecordEntry, ...]:
    raw = payload.get("entries")
    if not isinstance(raw, list):
        raise RecordError("record field 'entries' is not a list")
    entries: list[RecordEntry] = []
    for item in raw:
        if not isinstance(item, dict):
            raise RecordError("a record entry is not an object")
        entries.append(RecordEntry(str(item.get("file")), str(item.get("sha256")), item.get("seed")))  # type: ignore[arg-type]
    return tuple(entries)


def read_record(path: Path) -> GenerationRecord:
    """Parse a generation record. Only the verification rerun and the splitter's hash check call this."""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RecordError(f"{path} cannot be read as a record: {exc}") from exc
    if not isinstance(payload, dict) or payload.get("schema_version") != SCHEMA_VERSION:
        raise RecordError(f"{path} is not a schema-{SCHEMA_VERSION} generation record")
    revision, generated = _text(payload, "generation_base_revision"), _text(payload, "generated_at_utc")
    record = GenerationRecord(
        _text(payload, "dataset_id"),
        _text(payload, "plan_version"),
        _text(payload, "plan_sha256"),
        revision or "",
        generated or "",
        _entries(payload),
    )
    _check_record(record)
    return record
