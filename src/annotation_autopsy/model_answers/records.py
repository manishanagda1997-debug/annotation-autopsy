"""Run_Records, the Run_Folder files and the two Stage 4 tables (Requirement 7; design "Records", "Stage 4 tables").

One Run_Record is written for each attempt, as one line of ``run_records.jsonl`` in the Run_Folder. A line
is only appended, never changed, so a second attempt is a second record (R7.8). The Rendered_Prompt and the
raw response are separate files in the Run_Folder, with the key value already scrubbed. The two Stage 4
tables are written by ``ingest.study.tables.write_table`` into ``data/processed/<dataset_id>/``, in new
files, and never to a Shared_Table, a Linked_Table or the Loader's model tables (R7.6).

A model is identified by provider and requested model ID. No column of these tables names a worker or a
rater, and no provider reasoning content is stored in a table.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path
from typing import Any, Final

from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.study.tables import (
    MODEL_EVALUATION_FIXED,
    MODEL_EXPLANATION_COLUMNS,
    Cell,
    write_table,
)
from annotation_autopsy.model_answers.config import RUN_TYPE_CAPABILITY, RUN_TYPE_DATASET, RUN_TYPES

RUNS_DIR: Final[str] = "data/processed/model_runs"
CAPABILITY_RUNS_DIR: Final[str] = "data/processed/model_capability_runs"
RECORDS_FILE: Final[str] = "run_records.jsonl"
PROMPTS_FOLDER: Final[str] = "rendered_prompts"
RESPONSES_FOLDER: Final[str] = "raw_responses"
EVALUATION_TABLE: Final[str] = "model_answers_evaluation.csv"
EXPLANATION_TABLE: Final[str] = "model_answers_explanation.csv"
RECORD_VERSION: Final[str] = "run-record-v1"
STATUSES: Final[tuple[str, ...]] = ("ok", "invalid", "refused", "error", "skipped_budget")

RECORD_FIELDS: Final[tuple[str, ...]] = (
    "record_version", "run_id", "run_type", "dataset_id", "task_type", "case_key", "attempt", "retry_reason",
    "provider", "requested_model_id", "returned_model_id", "provider_model_version", "api_version",
    "requested_at_utc", "settings", "settings_sha256", "template_version", "prompt_sha256",
    "rendered_prompt_sha256", "rendered_prompt_file", "schema_version", "case_input_sha256", "cache_key",
    "cache_key_sha256", "presented_order", "provider_request_id", "client_observed_elapsed_ms",
    "input_tokens", "output_tokens", "reasoning_tokens", "usage_missing", "cost_usd", "price_record_sha256",
    "ledger_bucket", "status", "validation_outcome", "validation_reason", "refusal", "refusal_text",
    "error_class", "error_message_safe", "http_status", "finish_reason", "omitted_settings",
    "schema_keywords_removed", "answer_presented", "answer_original", "rationale", "raw_response_file",
    "raw_response_sha256",
)

EVALUATION_COLUMNS: Final[tuple[str, ...]] = (
    *MODEL_EVALUATION_FIXED,
    "task_type",
    "provider", "requested_model_id", "returned_model_id", "provider_model_version",
    "template_version", "prompt_sha256", "schema_version", "settings_sha256", "presented_order",
    "answer_original_json", "answer_presented_json",
    "status", "validation_outcome", "validation_reason", "refusal",
    "run_id", "provider_request_id", "requested_at_utc", "client_observed_elapsed_ms",
    "input_tokens", "output_tokens", "reasoning_tokens", "usage_missing", "cost_usd", "price_record_sha256", "ledger_bucket",
    "attempt", "retry_reason", "error_class", "error_message_safe",
)
EXPLANATION_COLUMNS: Final[tuple[str, ...]] = (
    *MODEL_EXPLANATION_COLUMNS,
    "evaluation_id", "run_id", "attempt", "template_version", "prompt_sha256",
)
EXPLANATION_FIELD_NAMES: Final[str] = '{"explanation_text":"rationale"}'


class RecordError(Exception):
    """A Run_Record is incomplete, or the records file holds a corrupt line. The run stops."""


# ---------------------------------------------------------------- paths


def runs_dir(run_type: str = RUN_TYPE_DATASET) -> str:
    """The folder that holds the Run_Folders of a run type. Capability runs have their own folder."""
    if run_type not in RUN_TYPES:
        raise RecordError(f"unknown run type {run_type!r}")
    return CAPABILITY_RUNS_DIR if run_type == RUN_TYPE_CAPABILITY else RUNS_DIR


def run_folder(root: Path, run_id: str, run_type: str = RUN_TYPE_DATASET) -> Path:
    return root / runs_dir(run_type) / run_id


def records_path(root: Path, run_id: str, run_type: str = RUN_TYPE_DATASET) -> Path:
    return run_folder(root, run_id, run_type) / RECORDS_FILE


def source_file_text(run_id: str) -> str:
    """The repository-relative path of a run's records file, as written in the ``source_file`` column."""
    return f"{RUNS_DIR}/{run_id}/{RECORDS_FILE}"


def attempt_slug(case_key: str, attempt: int) -> str:
    """A file-name-safe name for the files of one attempt. The Case_Key itself never appears in a file name."""
    return hashlib.sha256(f"{case_key}\n{attempt}".encode()).hexdigest()[:24]


def canonical_json(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- Run_Folder files


def write_text_file(folder: Path, name: str, text: str) -> str:
    """Write one stored file atomically and return its relative name. The file is never overwritten with other text."""
    target = folder / name
    data = text.encode("utf-8")
    if target.exists() and target.read_bytes() != data:
        raise RecordError(f"{name} already exists with other content")
    target.parent.mkdir(parents=True, exist_ok=True)
    write_bytes_atomic(target, data)
    return name


def rendered_prompt_text(system: str, user: str, schema: str) -> str:
    return canonical_json({"schema": schema, "system": system, "user": user}) + "\n"


# ---------------------------------------------------------------- records


def new_record(**values: Any) -> dict[str, Any]:
    """A Run_Record with exactly the fields of ``RECORD_FIELDS``. A missing or unknown field is refused."""
    values.setdefault("record_version", RECORD_VERSION)
    values.setdefault("run_type", RUN_TYPE_DATASET)
    missing = [name for name in RECORD_FIELDS if name not in values]
    extra = sorted(set(values) - set(RECORD_FIELDS))
    if missing or extra:
        raise RecordError(f"a Run_Record needs exactly its fields (missing {missing}, unexpected {extra})")
    if values["status"] not in STATUSES:
        raise RecordError(f"unknown status {values['status']!r}")
    if values["run_type"] not in RUN_TYPES:
        raise RecordError(f"unknown run type {values['run_type']!r}")
    return {name: values[name] for name in RECORD_FIELDS}


def append_record(path: Path, record: Mapping[str, Any]) -> None:
    """Append one line and force it to disk before the caller goes on (R10.12). Never rewrites a line."""
    if set(record) != set(RECORD_FIELDS):
        raise RecordError("a Run_Record needs exactly its fields")
    path.parent.mkdir(parents=True, exist_ok=True)
    data = (canonical_json(record) + "\n").encode("utf-8")
    with path.open("ab") as handle:
        handle.write(data)
        handle.flush()
        os.fsync(handle.fileno())


def read_records(path: Path) -> list[dict[str, Any]]:
    """Every record of a records file. A missing file is no records. A corrupt or incomplete line raises."""
    if not path.exists():
        return []
    raw = path.read_bytes()
    if not raw:
        return []
    if not raw.endswith(b"\n"):
        raise RecordError(f"{path.name}: the last line is incomplete (an interrupted write)")
    records: list[dict[str, Any]] = []
    for number, chunk in enumerate(raw.split(b"\n")[:-1], start=1):
        try:
            record = json.loads(chunk.decode("utf-8"))
        except (UnicodeDecodeError, ValueError) as exc:
            raise RecordError(f"{path.name}: line {number} is not valid JSON") from exc
        if not isinstance(record, dict) or set(record) != set(RECORD_FIELDS):
            raise RecordError(f"{path.name}: line {number} is not a complete Run_Record")
        records.append(record)
    return records


def run_folders(root: Path) -> list[Path]:
    """Every Run_Folder that holds a records file, sorted by name."""
    base = root / RUNS_DIR
    if not base.is_dir():
        return []
    return sorted(p for p in base.iterdir() if (p / RECORDS_FILE).is_file())


def collect_dataset_records(root: Path, dataset_id: str) -> list[dict[str, Any]]:
    """All records of one dataset, in fixed order: provider name, run ID, then the order of the attempts."""
    found: list[tuple[str, str, int, dict[str, Any]]] = []
    for folder in run_folders(root):
        for index, record in enumerate(read_records(folder / RECORDS_FILE)):
            if record["dataset_id"] == dataset_id and record["run_type"] == RUN_TYPE_DATASET:
                found.append((record["provider"], record["run_id"], index, record))
    return [record for *_, record in sorted(found, key=lambda item: item[:3])]


# ---------------------------------------------------------------- table rows


def evaluation_id(record: Mapping[str, Any]) -> str:
    return f"{record['run_id']}|{record['case_key']}|{record['attempt']}"


def _cell(value: object) -> Cell:
    """A table cell: ``None`` stays a Missing_Value, a flag is ``true`` or ``false``, a number is plain text."""
    if value is None:
        return None
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return f"{value:.9f}"
    if isinstance(value, int | str):
        return str(value)
    return canonical_json(value)


def _json_cell(value: object) -> Cell:
    return None if value is None else canonical_json(value)


def evaluation_row(record: Mapping[str, Any]) -> tuple[Cell, ...]:
    """One evaluation row. ``answer_original_json`` is null unless the answer is valid."""
    original = record["answer_original"] if record["status"] == "ok" else None
    cells: dict[str, Cell] = {
        "dataset_id": record["dataset_id"],
        "evaluation_id": evaluation_id(record),
        "model_id": record["requested_model_id"],
        "source_file": source_file_text(record["run_id"]),
        "task_id": record["case_key"],
        "answer_original_json": _json_cell(original),
        "answer_presented_json": _json_cell(record["answer_presented"]),
        "refusal": _cell(record["refusal"]),
    }
    return tuple(cells[name] if name in cells else _cell(record[name]) for name in EVALUATION_COLUMNS)


def to_evaluation_rows(records: Iterable[Mapping[str, Any]]) -> list[tuple[Cell, ...]]:
    """One evaluation row per attempt, in the order of the records."""
    return [evaluation_row(record) for record in records]


def to_explanation_rows(records: Iterable[Mapping[str, Any]]) -> list[tuple[Cell, ...]]:
    """One explanation row per attempt that carries a rationale, linked by ``evaluation_id``."""
    rows: list[tuple[Cell, ...]] = []
    for record in records:
        if record["rationale"] is None:
            continue
        link = evaluation_id(record)
        cells: dict[str, Cell] = {
            "dataset_id": record["dataset_id"],
            "explanation_id": f"{link}|explanation",
            "model_id": record["requested_model_id"],
            "source_file": source_file_text(record["run_id"]),
            "task_id": record["case_key"],
            "tied_to": "task",
            "response_ref": None,
            "explanation_text": record["rationale"],
            "original_field_names": EXPLANATION_FIELD_NAMES,
            "evaluation_id": link,
        }
        rows.append(tuple(cells[name] if name in cells else _cell(record[name]) for name in EXPLANATION_COLUMNS))
    return rows


def table_folder(root: Path, dataset_id: str) -> Path:
    """``data/processed/<dataset_id>/``. For DICES-350 the dataset ID is ``dices350``, so the folder is new."""
    return root / "data" / "processed" / dataset_id


def write_stage4_tables(root: Path, dataset_id: str, records: Sequence[Mapping[str, Any]] | None = None) -> tuple[Path, Path]:
    """Write both Stage 4 tables for a dataset from all its records, and return their paths."""
    rows = collect_dataset_records(root, dataset_id) if records is None else list(records)
    folder = table_folder(root, dataset_id)
    folder.mkdir(parents=True, exist_ok=True)
    evaluation, explanation = folder / EVALUATION_TABLE, folder / EXPLANATION_TABLE
    write_table(evaluation, EVALUATION_COLUMNS, to_evaluation_rows(rows))
    write_table(explanation, EXPLANATION_COLUMNS, to_explanation_rows(rows))
    return evaluation, explanation
