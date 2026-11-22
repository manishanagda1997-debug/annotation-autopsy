"""The splitter's one read of a generation record (R20.28, R20.29, design D10).

``verify_worker_count_file`` reads only the stored SHA-256 entry of the Worker_Count_File from its
Hash_Record or Split_Generation_Record, compares it with the SHA-256 of the file, and returns the
verified bytes. No other content of the record is read or used. Nothing is written or modified.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

from annotation_autopsy.ingest.study.records import RecordError, read_record


class WorkerCountFileError(Exception):
    """The Worker_Count_File cannot be used. The splitter stops and writes nothing."""

    def __init__(
        self,
        message: str,
        file_name: str,
        expected_sha256: str | None = None,
        observed_sha256: str | None = None,
        missing_path: str | None = None,
    ) -> None:
        super().__init__(message)
        self.file_name = file_name
        self.expected_sha256 = expected_sha256
        self.observed_sha256 = observed_sha256
        self.missing_path = missing_path


def _missing(path: Path, what: str, file_name: str) -> WorkerCountFileError:
    return WorkerCountFileError(f"the {what} is missing: {path.as_posix()}", file_name, missing_path=path.as_posix())


def verify_worker_count_file(counts_file: Path, record_file: Path) -> bytes:
    """Return the bytes of ``counts_file`` after they match the SHA-256 stored in ``record_file``."""
    name = counts_file.name
    if not counts_file.is_file():
        raise _missing(counts_file, "Worker_Count_File", name)
    if not record_file.is_file():
        raise _missing(record_file, "generation record of the Worker_Count_File", name)
    try:
        record = read_record(record_file)
    except RecordError as exc:
        raise WorkerCountFileError(f"the generation record cannot be used: {exc}", name) from exc
    entry = record.entry_for(name)
    if entry is None:
        raise WorkerCountFileError(f"the record {record_file.as_posix()} holds no SHA-256 for {name}", name)
    data = counts_file.read_bytes()
    observed = hashlib.sha256(data).hexdigest()
    if observed != entry.sha256:
        raise WorkerCountFileError(
            f"{name} does not match its record: expected {entry.sha256}, observed {observed}",
            name,
            expected_sha256=entry.sha256,
            observed_sha256=observed,
        )
    return data
