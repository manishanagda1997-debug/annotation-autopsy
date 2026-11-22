"""Study table schemas, writer and reader (R6.1 to R6.3, R6.6, R6.7, R6.12, R9.7, R9.8, R13.6).

CSV only. A Missing_Value (``None``) is written as an unquoted empty field; every other value,
including the empty text, ``0``, ``NA`` and ``" na "``, is written quoted (``csv.QUOTE_NOTNULL``,
Python 3.12 and later), so the reader returns the same cells. Writing goes through
``write_atomic``: a failure leaves no partial file. Rows are written in the order given and the
file has LF row terminators and no byte order mark.

This module routes no column by Field_Class. The loader decides which column goes to which table.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Iterable, Iterator, Sequence
from pathlib import Path

from annotation_autopsy.ingest.fileio import write_atomic
from annotation_autopsy.ingest.loader import LoadError

Cell = str | None
Row = tuple[Cell, ...]

SHARED_COLUMNS: tuple[str, ...] = (
    "dataset_id",
    "dataset_version",
    "worker_id",
    "task_id",
    "task_type",
    "instructions_ref",
    "human_response",
    "label_type",
    "label_value",
    "reason",
    "timing_value",
    "timing_unit",
    "timing_meaning",
    "original_record_id",
    "original_field_names",
)

MODEL_EVALUATION_FIXED: tuple[str, ...] = (
    "dataset_id",
    "evaluation_id",
    "model_id",
    "source_file",
    "task_id",
)

MODEL_EXPLANATION_COLUMNS: tuple[str, ...] = (
    "dataset_id",
    "explanation_id",
    "model_id",
    "source_file",
    "task_id",
    "tied_to",
    "response_ref",
    "explanation_text",
    "original_field_names",
)

GRAINS: tuple[str, ...] = ("record", "task")


class SimulatedRecordError(Exception):
    """A simulated record was found in a real-data table (R13.6). The message names the record."""


class TableWriteError(Exception):
    """A table could not be written: bad schema, bad row or missing Dataset_ID."""


def linked_columns(grain: str, mapped: Sequence[str]) -> tuple[str, ...]:
    """Columns of a Linked_Table: ``dataset_id``, the grain key, then the mapped columns in order."""
    if grain not in GRAINS:
        raise TableWriteError(f"unknown linked table grain: {grain!r}")
    key = "original_record_id" if grain == "record" else "task_id"
    return ("dataset_id", key, *mapped)


def model_evaluation_columns(mapped: Sequence[str]) -> tuple[str, ...]:
    """Columns of ``model_evaluation.csv``: the fixed columns, then the mapped columns in order."""
    return (*MODEL_EVALUATION_FIXED, *mapped)


def _check_columns(columns: Sequence[str]) -> None:
    if not columns or any(not isinstance(c, str) or c == "" for c in columns):
        raise TableWriteError("column names must be non-empty text")
    if len(set(columns)) != len(columns):
        raise TableWriteError("duplicate column names")


def _checked_rows(columns: Sequence[str], rows: Iterable[Sequence[Cell]]) -> Iterator[Row]:
    id_index = columns.index("dataset_id") if "dataset_id" in columns else None
    for number, row in enumerate(rows, start=1):
        if len(row) != len(columns):
            raise TableWriteError(f"row {number} has {len(row)} cells, {len(columns)} expected")
        if any(cell is not None and type(cell) is not str for cell in row):
            raise TableWriteError(f"row {number} has a cell that is neither text nor None")
        if id_index is not None and (row[id_index] is None or row[id_index] == ""):
            raise TableWriteError(f"row {number} has no dataset_id")
        yield tuple(row)


def write_table(path: Path, columns: Sequence[str], rows: Iterable[Sequence[Cell]]) -> None:
    """Write a table atomically. ``rows`` is consumed once; any error leaves no partial file."""
    _check_columns(columns)

    def write(handle: io.BufferedIOBase) -> None:
        text = io.TextIOWrapper(handle, encoding="utf-8", newline="", write_through=True)
        try:
            writer = csv.writer(text, quoting=csv.QUOTE_NOTNULL, lineterminator="\n")
            writer.writerow(list(columns))
            for row in _checked_rows(columns, rows):
                writer.writerow(row)
            text.flush()
        finally:
            text.detach()

    write_atomic(path, write)


def read_table(
    path: Path, expected_columns: Sequence[str] | None = None
) -> tuple[tuple[str, ...], list[Row]]:
    """Read a table written by ``write_table``. Unquoted empty fields come back as ``None``.

    A missing, unreadable, empty or undecodable file, a ragged record or a header that differs
    from ``expected_columns`` raises ``LoadError`` and returns no partial table.
    """
    if not path.is_file():
        raise LoadError(f"{path}: file is missing or is not a regular file")
    try:
        with path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.reader(handle, quoting=csv.QUOTE_NOTNULL, strict=True)
            header_row = next(reader, None)
            if header_row is None:
                raise LoadError(f"{path}: file is empty")
            if any(c is None or c == "" for c in header_row):
                raise LoadError(f"{path}: header has an empty column name")
            columns = tuple(c for c in header_row if c is not None)
            if len(set(columns)) != len(columns):
                raise LoadError(f"{path}: duplicate column names")
            if expected_columns is not None and columns != tuple(expected_columns):
                raise LoadError(f"{path}: header differs from the expected columns")
            rows: list[Row] = []
            for record in reader:
                if len(record) != len(columns):
                    raise LoadError(
                        f"{path}: record {reader.line_num} has {len(record)} fields, "
                        f"{len(columns)} expected"
                    )
                rows.append(tuple(record))
    except (UnicodeDecodeError, csv.Error, OSError) as exc:
        raise LoadError(f"{path}: cannot be read as text: {exc}") from exc
    return columns, rows


def _simulated_reason(columns: Sequence[str], row: Row) -> str | None:
    values = dict(zip(columns, row, strict=True))
    worker = values.get("worker_id")
    if worker is not None and worker.startswith("SIM-"):
        return "worker ID starts with SIM-"
    name = values.get("dataset_id")
    if name is not None and name.startswith("simulated_"):
        return "dataset name starts with simulated_"
    flag = values.get("is_simulated")
    if flag is not None and flag.strip().lower() == "true":
        return "is_simulated is true"
    return None


def read_shared_table(
    path: Path, expected_columns: Sequence[str] | None = SHARED_COLUMNS
) -> tuple[tuple[str, ...], list[Row]]:
    """Read a Shared_Table and reject simulated records (R13.6, R19.10)."""
    columns, rows = read_table(path, expected_columns)
    for number, row in enumerate(rows, start=1):
        reason = _simulated_reason(columns, row)
        if reason is not None:
            record = dict(zip(columns, row, strict=True)).get("original_record_id")
            label = f"record {record}" if record else f"row {number}"
            raise SimulatedRecordError(f"{path}: simulated {label}: {reason}")
    return columns, rows
