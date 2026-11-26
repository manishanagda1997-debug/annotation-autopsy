"""The Key_Join step: the only request-side code that reads a table (Requirement 5, criterion 4).

It reads the Allowlist columns and the key, nothing else. For a record-grain table (one row per
rating, keyed by ``original_record_id``) it also reads exactly two columns of the Shared_Table,
``original_record_id`` and ``task_id``, to attach the task ID. It reduces the rows to one
Case_Input per Case_Key. A Case whose rows do not all hold identical field values is excluded and
counted, and a Case with a missing value is excluded and counted. Nothing is repaired or guessed.
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.model_answers.allowlist import REPO_ROOT
from annotation_autopsy.model_answers.config import Allowlist

Row = Mapping[str, str | None]
ColumnReader = Callable[[Path, Sequence[str]], Iterator[Row]]

SHARED_RECORD_COLUMN = "original_record_id"
SHARED_TASK_COLUMN = "task_id"
EXCLUDED_DIFFERING = "differing_values"
EXCLUDED_MISSING = "missing_value"
CASE_INPUTS_FILE = "case_inputs.jsonl"
EXCLUSIONS_FILE = "case_input_exclusions.json"


class CaseInputError(Exception):
    """A table cannot be read as the Key_Join needs. The text names the file and the problem."""


@dataclass(frozen=True)
class CaseInput:
    """The text fields of one Case that may be sent. Only Allowlist fields, no label or other column."""

    case_key: str
    fields: Mapping[str, str]

    @property
    def sha256(self) -> str:
        return hashlib.sha256(_canonical({"case_key": self.case_key, "fields": dict(self.fields)}).encode()).hexdigest()


@dataclass(frozen=True)
class CaseInputs:
    cases: tuple[CaseInput, ...]
    excluded: Mapping[str, str] = field(default_factory=dict)
    """Case_Key to the exclusion reason."""
    rows_without_case: int = 0
    """Rows that carry no Case_Key: a record without a task, or an empty key."""


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def read_columns(path: Path, columns: Sequence[str]) -> Iterator[Row]:
    """Yield one mapping per row holding only ``columns``. An unquoted empty field is ``None``."""
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle, quoting=csv.QUOTE_NOTNULL, strict=True)
            header = next(reader, None)
            if header is None:
                raise CaseInputError(f"{path}: file is empty")
            missing = [c for c in columns if c not in header]
            if missing:
                raise CaseInputError(f"{path}: column {missing[0]!r} is missing")
            positions = [header.index(c) for c in columns]
            for record in reader:
                if len(record) != len(header):
                    raise CaseInputError(f"{path}: record {reader.line_num} has {len(record)} fields, {len(header)} expected")
                yield {c: record[i] for c, i in zip(columns, positions, strict=True)}
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise CaseInputError(f"{path}: cannot be read as text: {exc}") from exc


def _task_by_record(allowlist: Allowlist, root: Path, read: ColumnReader) -> dict[str, str]:
    assert allowlist.shared_table_path is not None
    path = root / allowlist.shared_table_path
    mapping: dict[str, str] = {}
    for row in read(path, (SHARED_RECORD_COLUMN, SHARED_TASK_COLUMN)):
        record, task = row[SHARED_RECORD_COLUMN], row[SHARED_TASK_COLUMN]
        if record is None or task is None or record == "" or task == "":
            continue
        if mapping.setdefault(record, task) != task:
            raise CaseInputError(f"{path}: one record is joined to two tasks")
    return mapping


def _case_key(allowlist: Allowlist, row: Row, tasks: Mapping[str, str] | None) -> str | None:
    value = row[allowlist.table_key_column]
    if not value:
        return None
    return tasks.get(value) if tasks is not None else value


def build_case_inputs(
    allowlist: Allowlist,
    root: Path = REPO_ROOT,
    *,
    read: ColumnReader = read_columns,
    case_keys: Collection[str] | None = None,
) -> CaseInputs:
    """Build one Case_Input per Case_Key. ``case_keys`` limits the result; ``read`` is injectable for tests."""
    tasks = _task_by_record(allowlist, root, read) if allowlist.grain == "record" else None
    columns = (allowlist.table_key_column, *allowlist.field_columns)
    wanted = None if case_keys is None else frozenset(case_keys)
    seen: dict[str, tuple[str | None, ...]] = {}
    excluded: dict[str, str] = {}
    without_case = 0
    for row in read(root / allowlist.table_path, columns):
        key = _case_key(allowlist, row, tasks)
        if key is None:
            without_case += 1
            continue
        if wanted is not None and key not in wanted:
            continue
        values = tuple(row[c] for c in allowlist.field_columns)
        if any(v is None or v == "" for v in values):
            excluded.setdefault(key, EXCLUDED_MISSING)
        elif seen.setdefault(key, values) != values:
            excluded[key] = EXCLUDED_DIFFERING
    cases = tuple(
        CaseInput(key, dict(zip(allowlist.field_columns, (v or "" for v in values), strict=True)))
        for key, values in sorted(seen.items())
        if key not in excluded
    )
    return CaseInputs(cases, dict(sorted(excluded.items())), without_case)


def write_case_inputs(result: CaseInputs, run_folder: Path) -> None:
    """Write the Case_Inputs and the exclusion list into a Run_Folder (git-ignored, holds dataset text)."""
    run_folder.mkdir(parents=True, exist_ok=True)
    lines = [
        _canonical({"case_key": c.case_key, "case_input_sha256": c.sha256, "fields": dict(c.fields)}) for c in result.cases
    ]
    write_bytes_atomic(run_folder / CASE_INPUTS_FILE, ("\n".join(lines) + ("\n" if lines else "")).encode("utf-8"))
    summary = {"excluded": dict(result.excluded), "rows_without_case": result.rows_without_case, "case_count": len(result.cases)}
    write_bytes_atomic(run_folder / EXCLUSIONS_FILE, (_canonical(summary) + "\n").encode("utf-8"))
