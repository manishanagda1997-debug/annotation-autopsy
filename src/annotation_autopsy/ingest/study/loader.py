"""Study-dataset loader (R5, R6, R8, R9, R21; design C5).

``load_dataset`` reads the collected files of one Study_Dataset and routes every source record,
field by field, into the Shared_Table, the Linked_Tables, the model evaluation and explanation
tables, and the research-only attribute file. Values are text exactly as read. A Missing_Value
is produced only by ``apply_missing_code`` on a documented code.

Order of work: (1) plan from the mapping, Scope_Decision and Dataset_Record; (2) raw files
compared with the Pin_File; (3) every header checked, then every record routed once to validate
and count, with nothing written; (4) tables written, one atomic file each. A failure in steps
1 to 3 writes nothing.

Routing rules written for this loader (the design leaves them open):

* A mapping group is one Scope_Decision group. By default a group yields Shared_Table rows only when
  it has a ``shared.*`` target other than ``shared.worker_id`` and ``shared.task_id``; those two alone
  serve as the key of research-only rows (annotator table) or of a task-grain linked table. The one
  exception is the explicit ``### Shared rows`` opt-in of the group (``GroupMapping.shared_rows``): a
  group that maps both keys and nothing else then yields exactly one Shared_Table row per source
  record, with the keys, the record ID and no other value. The opt-in is refused, never ignored, for
  a model group, a group with a Judgement_List, a group without both keys and a group that already
  maps another shared field. A group without the opt-in is loaded exactly as before.
* A group with ``model_eval.*`` or ``model_expl.*`` targets has no ``shared.*`` target at all.
* ``model_expl.task_comment`` is tied to the task; ``model_expl.response_<ref>`` is tied to the
  response ``<ref>``. Any other explanation target is refused.
* ``model_input.<field>`` columns go to the linked table ``model_input``: record grain for a group
  without a Judgement_List, task grain (one row per parent record) for a group with one. A target
  ``model_input.<source_column>.<key>`` takes only that one key of the column's JSON object (design D29).
* The research-only file is written to the path the caller gives and is never read here.
* JSON records are read from the top-level list (the Scope_Decision has no record path).

A group whose mapping declares a Judgement_List (R5.17, R6.13, R6.14, R9.12 to R9.16, design C5) takes
a separate branch: each parent record is expanded into one routed judgement per list element, and
the dataset-wide identity checks run in ``_collect_stats`` before ``out.mkdir`` and before any
writer is called. Every other group takes the code path described above unchanged.
"""

from __future__ import annotations

import hashlib
import json
import os
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

from annotation_autopsy.ingest.fileio import sha256_file, write_bytes_atomic
from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.classes import derived_target_forbidden, target_kind, target_table
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, ScopeFile
from annotation_autopsy.ingest.study.field_mapping import (
    MODEL_EVALUATION_GROUP_ID,
    TASK_ID_BASIS_CONTENT_HASH,
    TASK_ID_BASIS_RECORD_POSITION,
    TASK_ID_TARGET,
    GroupMapping,
    JudgementList,
    MappedColumn,
    StudyMapping,
    apply_missing_code,
    check_columns,
    element_parts,
    model_input_key,
    RecordRules,
    TaskIdRule,
    field_path_parts,
    records_problems,
    shared_rows_problems,
    task_id_rule_problems,
)
from annotation_autopsy.ingest.study.parquet import read_parquet_header, read_parquet_records
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.pinning import raw_root
from annotation_autopsy.ingest.study.tables import (
    MODEL_EXPLANATION_COLUMNS,
    SHARED_COLUMNS,
    Cell,
    linked_columns,
    model_evaluation_columns,
    write_table,
)
from annotation_autopsy.ingest.study.tabular import (
    cell_text,
    json_id_text,
    parse_json_text,
    read_header_line,
    read_headerless_records,
    read_json_objects,
    json_kind,
    read_json_records,
    read_records,
)
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id

SCHEMA_VERSION = 1
TABULAR_FORMATS: tuple[str, ...] = ("csv", "tsv", "jsonl", "json", "parquet", "jsonl.gz")
DEFAULT_DELIMITERS: Mapping[str, str] = {"csv": ",", "tsv": "\t"}
SHARED_TARGET_FIELDS: tuple[str, ...] = (
    "worker_id",
    "task_id",
    "task_type",
    "instructions_ref",
    "human_response",
    "label_type",
    "label_value",
    "reason",
    "timing_value",
)
KEY_ONLY_FIELDS: tuple[str, ...] = ("worker_id", "task_id")
EVAL_FIXED_TARGETS: tuple[str, ...] = ("model_id", "task_id")
MODEL_INPUT_TABLE = "model_input"
TASK_COMMENT = "task_comment"
RESPONSE_PREFIX = "response_"
ORIGINAL_NAME_FIELDS: tuple[str, ...] = ("human_response", "label_value", "reason", "timing_value")
JUDGEMENT_FORMATS: tuple[str, ...] = ("json", "jsonl", "jsonl.gz")
# Stands in for the task ID column of a Judgement_List group whose task ID basis is "record_position". The source
# has no task ID; the value is the Derived_Task_ID ``<canonical_path>#<1-based record number>`` of the parent record.
RECORD_POSITION_SOURCE = "<record position>"
# Stands in for the task ID column of a flat group with a ``### Task ID`` rule: the Content_Task_ID of the record.
CONTENT_TASK_SOURCE = "<content task id>"
ORIGINAL_RECORD_ID_FIELD = "original_record_id"
BASIS_SOURCE = "source"
BASIS_DERIVED = "derived_position"
ALLOWED_CASE_KEYS: Mapping[str, str] = {
    "missing": "allow_missing",
    "null": "allow_null",
    "non_list": "allow_non_list",
}
CASE_DESCRIPTIONS: Mapping[str, str] = {
    "missing": "absent (case: missing)",
    "null": "a JSON null (case: null)",
    "non_list": "not a list (case: non_list)",
}
JUDGEMENT_COUNT_NAMES: tuple[str, ...] = (
    "tasks",
    "judgements",
    "tasks_empty_list",
    "tasks_allowed_missing",
    "tasks_allowed_null",
    "tasks_allowed_non_list",
)
CASE_COUNTERS: Mapping[str, str] = {
    "empty_list": "tasks_empty_list",
    "missing": "tasks_allowed_missing",
    "null": "tasks_allowed_null",
    "non_list": "tasks_allowed_non_list",
}

Row = tuple[Cell, ...]


# ------------------------------------------------------------------ identity of judgements


def derived_task_id(canonical_path: str, record_number: int) -> str:
    """Derived_Task_ID: the Canonical_Path, ``#`` and the 1-based record number in plain decimal digits.

    The record number counts the records of the file in their original order, from 1, as the JSON readers number
    them (a blank line is not a record). Like the Derived_Annotation_ID it is valid only within one Revision.
    """
    if record_number < 1:
        raise ValueError("a record number starts at 1")
    return f"{canonical_path}#{record_number}"


def content_task_id(values: Sequence[str]) -> str:
    """Content_Task_ID: the first value, ``#``, and the SHA-256 of the compact JSON array of all the values.

    The array keeps the order of the rule's fields, so the same values in another order give another ID. Equal
    values give the same ID, so repeated judgements of one item share one task ID.
    """
    if not values or values[0].strip() == "":
        raise ValueError("the first value of a Content_Task_ID must be a non-empty text")
    encoded = json.dumps(list(values), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return f"{values[0]}#{hashlib.sha256(encoded).hexdigest()}"


def derived_annotation_id(task_id: str, position: int) -> str:
    """Derived_Annotation_ID: the task ID, ``#`` and the zero-based position in plain decimal digits."""
    return f"{task_id}#{position}"


def split_annotation_id(text: str) -> tuple[str, int]:
    """Inverse of ``derived_annotation_id``: split at the LAST ``#``; the right part is plain digits.

    A task ID may itself hold ``#``, so only the last one separates the position.
    """
    task_id, separator, tail = text.rpartition("#")
    if separator == "" or not tail.isascii() or not tail.isdigit() or tail != str(int(tail)):
        raise ValueError("not a Derived_Annotation_ID")
    return task_id, int(tail)


def effective_key(row: Sequence[Cell] | Mapping[str, Cell]) -> tuple[str, str, str]:
    """``(dataset_id, dataset_version, original_record_id)`` of a Shared_Table row (R6.14).

    ``row`` is a Shared_Table row in ``SHARED_COLUMNS`` order or a mapping by column name. The
    Annotation_ID alone is not a key across Revisions; this triple is.
    """
    if isinstance(row, Mapping):
        cells: Mapping[str, Cell] = row
    else:
        try:
            cells = dict(zip(SHARED_COLUMNS, row, strict=True))
        except ValueError:
            raise _fail("effective_key: the row does not have the Shared_Table columns") from None
    dataset_id = cells.get("dataset_id")
    version = cells.get("dataset_version")
    record_id = cells.get(ORIGINAL_RECORD_ID_FIELD)
    if not dataset_id or not version or not record_id:
        raise _fail("effective_key: dataset_id, dataset_version and original_record_id must all have a value")
    return dataset_id, version, record_id


# ------------------------------------------------------------------ results


@dataclass(frozen=True)
class LoadSummary:
    dataset_id: str
    output_dir: Path
    written: tuple[str, ...]
    counts: Mapping[str, int]
    inconsistent_workers: Mapping[str, tuple[str, ...]]


def check_attribute_consistency(
    observed: Mapping[str, Mapping[str, Collection[str | None]]],
) -> dict[str, tuple[str, ...]]:
    """Worker key -> sorted field names that have more than one distinct value (R5.7).

    The result holds keys and field names only, never a value.
    """
    found: dict[str, tuple[str, ...]] = {}
    for key, fields in observed.items():
        bad = sorted(name for name, values in fields.items() if len(set(values)) > 1)
        if bad:
            found[key] = tuple(bad)
    return found


# ------------------------------------------------------------------ plan


@dataclass(frozen=True)
class _Group:
    group_id: str
    files: tuple[ScopeFile, ...]
    columns: tuple[MappedColumn, ...]
    shared: Mapping[str, MappedColumn]
    linked: Mapping[str, tuple[MappedColumn, ...]]
    evals: Mapping[str, MappedColumn]
    expls: tuple[tuple[str, MappedColumn, str, str | None], ...]
    inputs: Mapping[str, MappedColumn]
    research: tuple[MappedColumn, ...]
    makes_shared: bool
    timing_units: Mapping[str, str]
    judgement: JudgementList | None = None
    parent_columns: tuple[MappedColumn, ...] = ()
    element_columns: tuple[MappedColumn, ...] = ()
    id_column: MappedColumn | None = None
    key_only_rows: bool = False
    """The group opted in to one key-only Shared_Table row per source record (``### Shared rows``)."""
    records_declared: bool = False
    """The group declares ``### Records``; only then does ``load_checks.json`` get the ``records`` key."""
    positions: tuple[str, ...] = ()
    """Source column of each position of a headerless file, in file order; empty when the files have a header."""
    required_links: tuple[tuple[str, str], ...] = ()
    """(link name, source column) of every key each record must carry (R8.4)."""
    task_rule: TaskIdRule | None = None
    """The ``### Task ID`` rule of a flat JSON group: the task ID is the Content_Task_ID of each record."""


@dataclass(frozen=True)
class _Plan:
    dataset_id: str
    version: str
    groups: tuple[_Group, ...]
    linked: Mapping[str, tuple[str, tuple[str, ...]]]
    eval_columns: tuple[str, ...] | None
    research_columns: tuple[str, ...]
    task_grain_groups: frozenset[tuple[str, str]]
    file_model_ids: Mapping[str, str] = field(default_factory=dict)
    """File path -> model identifier declared in the Scope_Decision (files without a mapped column only)."""


class RawFileError(LoadError):
    """A raw file differs from its Pin_File entry (R9.6)."""


class MissingRawFileError(RawFileError):
    """A file listed in the Pin_File is missing from the raw folder (a missing input, not a mismatch)."""


def _fail(message: str) -> LoadError:
    return LoadError(message)


def _unique_field(seen: dict[str, MappedColumn], name: str, column: MappedColumn, group_id: str) -> None:
    if name in seen:
        raise _fail(f"group {group_id}: target field {name!r} is used by two columns")
    seen[name] = column


def _input_key(group_id: str, name: str, column: MappedColumn) -> str | None:
    """Object key of a nested ``model_input`` target, None for an ordinary field (design D29)."""
    try:
        return model_input_key(column.source_column, name)
    except ValueError as error:
        raise _fail(f"group {group_id}: column {column.source_column!r}: {error}") from None


def _pick_key(where: str, group_id: str, column: MappedColumn, key: str, source: Any) -> str:
    """Cell text of one key of a parsed JSON object; errors name group, column, key and place, never a value."""
    prefix = f"{where}: group {group_id}: model_input column {column.source_column!r} key {key!r}"
    if not isinstance(source, dict):
        raise _fail(f"{prefix}: the column value is not a JSON object")
    if key not in source:
        raise _fail(f"{prefix}: the JSON object has no such key")
    return cell_text(source[key])


def _input_values(
    group: _Group, values: Mapping[str, Cell], source: Mapping[str, Any], where: str, *, parse: bool
) -> dict[str, Cell]:
    """Model_Input cells of one record by field name.

    An ordinary field is the column's cell as routed. A nested field takes only its one key from the
    column's JSON object: ``source`` holds the raw cell text when ``parse`` is true (flat group, parsed
    with the reader's exact-number rules) and the already parsed value otherwise (Judgement_List group).
    """
    cells: dict[str, Cell] = {}
    for name, column in group.inputs.items():
        key = _input_key(group.group_id, name, column)
        if key is None:
            cells[name] = values[column.source_column]
            continue
        raw = source[column.source_column]
        if parse:
            try:
                raw = parse_json_text(raw)
            except (ValueError, RecursionError):
                raise _fail(
                    f"{where}: group {group.group_id}: model_input column {column.source_column!r} key {key!r}: "
                    "the column value is not valid JSON"
                ) from None
        cells[name] = _pick_key(where, group.group_id, column, key, raw)
    return cells


def _tie(group_id: str, name: str) -> tuple[str, str | None]:
    if name == TASK_COMMENT:
        return "task", None
    if name.startswith(RESPONSE_PREFIX) and len(name) > len(RESPONSE_PREFIX):
        return "response", name[len(RESPONSE_PREFIX):]
    raise _fail(
        f"group {group_id}: explanation target {name!r} must be {TASK_COMMENT!r} or "
        f"'{RESPONSE_PREFIX}<ref>' so that its tie is known"
    )


def _timing_units(group_id: str, column: MappedColumn, record: DatasetRecord) -> str:
    for entry in record.timing:
        if entry.field == column.source_column:
            return entry.unit
    raise _fail(f"group {group_id}: timing column {column.source_column!r} has no Dataset_Record timing entry")


def _element_id_column(columns: Sequence[MappedColumn], judgement: JudgementList | None) -> MappedColumn | None:
    if judgement is None or judgement.element_id_field is None:
        return None
    wanted = f"{judgement.list_field}[].{judgement.element_id_field}"
    return next((c for c in columns if c.source_column == wanted), None)


def _record_position_column() -> MappedColumn:
    """The task ID column of a group whose task ID basis is ``record_position``; it is not a source column."""
    return MappedColumn(
        source_column=RECORD_POSITION_SOURCE,
        internal_name="task_id",
        field_class="shared",
        target=TASK_ID_TARGET,
        derived=False,
        source_location="record position in the file",
        missing_codes=(),
        missing_code_source="none documented",
        marker="",
        note="Derived_Task_ID: <canonical_path>#<1-based record number>",
    )


def _build_group(
    group_id: str,
    columns: Sequence[MappedColumn],
    files: Sequence[ScopeFile],
    record: DatasetRecord,
    judgement: JudgementList | None = None,
    key_only_rows: bool = False,
    records: RecordRules | None = None,
    task_rule: TaskIdRule | None = None,
) -> _Group:
    id_column = _element_id_column(columns, judgement)
    shared: dict[str, MappedColumn] = {}
    evals: dict[str, MappedColumn] = {}
    inputs: dict[str, MappedColumn] = {}
    linked: dict[str, list[MappedColumn]] = {}
    expls: list[tuple[str, MappedColumn, str, str | None]] = []
    research: list[MappedColumn] = []
    units: dict[str, str] = {}
    for column in columns:
        kind = target_kind(column.target)
        name = column.target.partition(".")[2]
        if column.derived and (column.field_class == "shared" or derived_target_forbidden(column.target)):
            raise _fail(f"group {group_id}: derived column {column.source_column!r} cannot feed {column.target!r}")
        if kind == "shared":
            if name == ORIGINAL_RECORD_ID_FIELD and column is id_column and id_column is not None:
                continue  # supplies original_record_id (the Annotation_ID) of a Judgement_List group only
            if name not in SHARED_TARGET_FIELDS:
                raise _fail(f"group {group_id}: {column.target!r} is not a loadable Shared_Table field")
            _unique_field(shared, name, column, group_id)
            if name == "timing_value":
                units[column.source_column] = _timing_units(group_id, column, record)
        elif kind == "linked":
            table = target_table(column.target) or ""
            linked.setdefault(table, []).append(column)
        elif kind == "model_eval":
            if name in ("evaluation_id", "source_file"):
                raise _fail(f"group {group_id}: {column.target!r} is generated by the loader")
            _unique_field(evals, name, column, group_id)
        elif kind == "model_expl":
            tied_to, ref = _tie(group_id, name)
            expls.append((name, column, tied_to, ref))
        elif kind == "model_input":
            _input_key(group_id, name, column)  # refuses a deeper path or a foreign source column
            _unique_field(inputs, name, column, group_id)
        elif kind == "research":
            research.append(column)
    is_model = bool(evals or expls) or group_id == MODEL_EVALUATION_GROUP_ID
    if is_model and shared:
        raise _fail(f"group {group_id}: a model evaluation group cannot have shared.* targets")
    if research and "worker_id" not in shared:
        raise _fail(f"group {group_id}: research-only columns need a shared.worker_id column to key them")
    if judgement is not None and judgement.task_id_basis == TASK_ID_BASIS_RECORD_POSITION:
        shared["task_id"] = _record_position_column()
    if task_rule is not None:
        shared["task_id"] = replace(_record_position_column(), source_column=CONTENT_TASK_SOURCE,
                                    source_location="Task ID rule", note="Content_Task_ID: <first value>#<SHA-256>")
    makes_shared = key_only_rows or any(name not in KEY_ONLY_FIELDS for name in shared)
    parents = tuple(c for c in columns if judgement is not None and element_parts(c.source_column) is None)
    elements = tuple(c for c in columns if judgement is not None and element_parts(c.source_column) is not None)
    links = tuple((name, shared[name].source_column) for name in records.required_links) if records else ()
    return _Group(
        group_id, tuple(files), tuple(columns), shared,
        {t: tuple(c) for t, c in linked.items()}, evals, tuple(expls), inputs, tuple(research),
        makes_shared, units, judgement, parents, elements, id_column, key_only_rows,
        records_declared=records is not None, positions=records.positions if records else (), required_links=links,
        task_rule=task_rule,
    )


def _check_judgement_group(group_id: str, mapped: GroupMapping, scope: ScopeDecision) -> None:
    """Refusals that apply to a Judgement_List group before anything is read or written."""
    wrong = sorted(
        f"{f.path} ({f.format})"
        for f in scope.files
        if f.role == "collect" and f.group == group_id and f.format not in JUDGEMENT_FORMATS
    )
    if wrong:
        raise _fail(
            f"group {group_id}: a group with a Judgement_List needs json, jsonl or jsonl.gz files only; refused: "
            + ", ".join(wrong)
        )
    on_elements = [
        c.source_column
        for c in mapped.columns
        if target_kind(c.target) == "model_input" and element_parts(c.source_column) is not None
    ]
    if on_elements:
        raise _fail(
            f"group {group_id}: table {MODEL_INPUT_TABLE!r} is task grain and cannot take element columns "
            f"of a Judgement_List: {', '.join(on_elements)}"
        )


def _check_records(group_id: str, mapped: GroupMapping, files: Sequence[ScopeFile]) -> None:
    """Refusals of a ``### Records`` group before anything is read or written (a mapping built in code included)."""
    rules = mapped.records
    if rules is None:
        return
    refused = records_problems(group_id, mapped.columns, mapped.judgement_list, rules)
    if rules.positions:
        refused += [
            f"{f.path}: group {group_id}: a headerless layout needs a csv or tsv file, not {f.format!r}"
            for f in files if f.format not in DEFAULT_DELIMITERS
        ]
    if refused:
        raise _fail("; ".join(refused))


def _check_declared_model_ids(mapping: StudyMapping, scope: ScopeDecision) -> None:
    """A Scope_Decision ``model_id`` is never ignored: its file must be routed to a model output.

    Structural check only: the file must be a tabular format the loader reads, its group must be in
    the Field_Mapping, and that group must map at least one ``model_eval.*`` or ``model_expl.*`` target.
    """
    for file in scope.files:
        if file.role != "collect" or file.model_id is None:
            continue
        where = f"{file.path}: group {file.group}"
        if file.format not in TABULAR_FORMATS:
            raise _fail(f"{where}: model_id is declared but the file format {file.format!r} is not read by the loader")
        mapped = mapping.groups.get(file.group)
        if mapped is None:
            raise _fail(f"{where}: model_id is declared but the group is not in the Field_Mapping")
        if not any(target_kind(c.target) in ("model_eval", "model_expl") for c in mapped.columns):
            raise _fail(f"{where}: model_id is declared but the group has no model_eval or model_expl target")


def _build_plan(mapping: StudyMapping, scope: ScopeDecision, record: DatasetRecord, dataset_id: str) -> _Plan:
    if mapping.dataset_id != dataset_id or record.dataset_id != dataset_id:
        raise _fail("mapping, Dataset_Record and requested dataset do not name the same dataset")
    _check_declared_model_ids(mapping, scope)
    collected = [f for f in scope.files if f.role == "collect" and f.format in TABULAR_FORMATS]
    unmapped = sorted({f.path for f in collected if f.group not in mapping.groups})
    if unmapped:
        raise _fail("collected files in a group without a mapping: " + ", ".join(unmapped))
    groups: list[_Group] = []
    for group_id, mapped in mapping.groups.items():
        if mapped.judgement_list is not None:
            _check_judgement_group(group_id, mapped, scope)
        files = [f for f in collected if f.group == group_id]
        if not files:
            raise _fail(f"mapping group {group_id!r} has no collected tabular file in the Scope_Decision")
        if mapped.shared_rows is not None:
            # The opt-in is refused, never ignored, before anything is read or written (a mapping built in code
            # reaches the same rules as a parsed file).
            refused = shared_rows_problems(group_id, mapped.columns, mapped.judgement_list, mapped.shared_rows)
            if refused:
                raise _fail("; ".join(refused))
        if mapped.records is not None:
            _check_records(group_id, mapped, files)
        if mapped.task_id_rule is not None:
            _check_task_rule(group_id, mapped, files)
        groups.append(_build_group(group_id, mapped.columns, files, record, mapped.judgement_list,
                                   mapped.shared_rows is not None, mapped.records, mapped.task_id_rule))
    linked = _linked_schema(mapping, groups)
    for group in groups:
        for table, mapped_columns in group.linked.items():
            on_elements = [c.source_column for c in mapped_columns if c in group.element_columns]
            if on_elements and linked[table][0] == "task":
                raise _fail(
                    f"group {group.group_id}: task-grain table {table!r} cannot take element columns "
                    f"of a Judgement_List: {', '.join(on_elements)}"
                )
    evals = [g for g in groups if g.evals or g.expls]
    eval_names: list[str] = []
    for group in evals:
        eval_names += [n for n in group.evals if n not in eval_names and n not in EVAL_FIXED_TARGETS]
    research: list[str] = []
    for group in groups:
        research += [c.internal_name for c in group.research if c.internal_name not in research]
    task_grain = frozenset((g.group_id, t) for g in groups for t in g.linked if linked[t][0] == "task")
    for group_id, table in task_grain:
        if "task_id" not in next(g for g in groups if g.group_id == group_id).shared:
            raise _fail(f"group {group_id}: task-grain table {table!r} needs a shared.task_id column")
    file_model_ids = _file_model_ids(evals)
    return _Plan(
        dataset_id, record.revision, tuple(groups), linked,
        model_evaluation_columns(eval_names) if any(g.evals for g in groups) else None,
        tuple(research), task_grain, file_model_ids,
    )


def _file_model_ids(model_groups: Sequence[_Group]) -> dict[str, str]:
    """Decide the model identifier of every file of the model groups: exactly one declared source per file.

    The source is the group's mapped ``model_eval.model_id`` column or the file's Scope_Decision
    ``model_id``. It is never taken from a file name, folder name or path.
    """
    declared: dict[str, str] = {}
    for group in model_groups:
        mapped = "model_id" in group.evals
        for file in group.files:
            if mapped and file.model_id is not None:
                raise _fail(
                    f"{file.path}: group {group.group_id}: the model identifier is given twice, by the mapped "
                    "model_id column and by the Scope_Decision model_id"
                )
            if not mapped and file.model_id is None:
                raise _fail(
                    f"{file.path}: group {group.group_id}: no model identifier: map a model_eval.model_id column "
                    "or declare model_id for the file in the Scope_Decision"
                )
            if file.model_id is not None:
                declared[file.path] = file.model_id
    return declared


def _linked_schema(mapping: StudyMapping, groups: Sequence[_Group]) -> dict[str, tuple[str, tuple[str, ...]]]:
    schema: dict[str, tuple[str, tuple[str, ...]]] = {}
    for name, spec in mapping.linked_tables.items():
        names: list[str] = []
        for group in groups:
            names += [c.internal_name for c in group.linked.get(name, ()) if c.internal_name not in names]
        if names:
            linked_columns(spec.grain, names)  # grain check
            schema[name] = (spec.grain, tuple(names))
    inputs: list[str] = []
    for group in groups:
        inputs += [n for n in group.inputs if n not in inputs]
    if inputs:
        if MODEL_INPUT_TABLE in mapping.linked_tables:
            raise _fail(f"linked table name {MODEL_INPUT_TABLE!r} is reserved for model_input.* columns")
        # A group with a Judgement_List writes one row per parent record (task grain, R5.18); any other
        # group keeps one row per source record. One table has one grain, so a mix is refused.
        by_grain: dict[str, list[str]] = {"record": [], "task": []}
        for group in groups:
            if group.inputs:
                by_grain["task" if group.judgement is not None else "record"].append(group.group_id)
        if by_grain["record"] and by_grain["task"]:
            raise _fail(
                f"table {MODEL_INPUT_TABLE!r} would mix grains: task grain from groups with a Judgement_List "
                f"({', '.join(by_grain['task'])}) and record grain from {', '.join(by_grain['record'])}"
            )
        schema[MODEL_INPUT_TABLE] = ("task" if by_grain["task"] else "record", tuple(inputs))
    return schema


# ------------------------------------------------------------------ raw files


def _raw_path(base: Path, canonical: str) -> Path:
    return base.joinpath(*canonical.split("/"))


def _verify_raw(base: Path, plan: _Plan, pin: PinFile) -> dict[str, str]:
    """Compare size and SHA-256 of every file the loader reads with its Pin_File entry (R9.6)."""
    entries = {e.path: e for e in pin.entries}
    digests: dict[str, str] = {}
    for group in plan.groups:
        for file in group.files:
            entry = entries.get(file.path)
            if entry is None:
                raise _fail(f"{file.path}: no Pin_File entry")
            path = _raw_path(base, file.path)
            if not path.is_file():
                raise MissingRawFileError(f"{file.path}: raw file is missing")
            size, digest = path.stat().st_size, sha256_file(path)
            if size != entry.size or digest != entry.sha256:
                raise RawFileError(
                    f"{file.path}: raw file differs from the pin: expected size {entry.size} sha256 "
                    f"{entry.sha256}, observed size {size} sha256 {digest}"
                )
            digests[file.path] = digest
    return digests


# ------------------------------------------------------------------ routing


@dataclass
class _Routed:
    shared: Row | None = None
    linked: dict[str, Row] = field(default_factory=dict)
    evaluation: Row | None = None
    explanations: list[Row] = field(default_factory=list)
    research: tuple[str, dict[str, Cell]] | None = None
    unusable_research_key: bool = False
    elements: dict[str, int] = field(default_factory=dict)
    source_file: str = ""
    judgement: _JudgementRef | None = None


def _check_header(path: Path, file: ScopeFile, group: _Group) -> list[str]:
    delimiter = file.delimiter or DEFAULT_DELIMITERS[file.format]
    header = read_header_line(path, delimiter)
    problems = check_columns(header, _group_mapping(group))
    if not problems.ok:
        raise _fail(f"{file.path}: header check failed: {problems.describe()}")
    return header


def _group_mapping(group: _Group) -> GroupMapping:
    return GroupMapping(group.group_id, group.columns)


def _source_records(path: Path, file: ScopeFile, group: _Group) -> Iterator[dict[str, str]]:
    if file.format in DEFAULT_DELIMITERS:
        delimiter = file.delimiter or DEFAULT_DELIMITERS[file.format]
        if group.positions:  # declared headerless layout (### Records); a header is never detected
            for cells in read_headerless_records(path, len(group.positions), delimiter):
                yield dict(zip(group.positions, cells, strict=True))
            return
        header = _check_header(path, file, group)
        for record in read_records(path, header, delimiter):
            yield dict(zip(header, record, strict=True))
        return
    if file.format == "parquet":
        header = read_parquet_header(path)  # schema only: no data page is read before the check below
        problems = check_columns(header, _group_mapping(group))
        if not problems.ok:
            raise _fail(f"{file.path}: header check failed: {problems.describe()}")
        for cells in read_parquet_records(path, header):
            yield dict(zip(header, cells, strict=True))
        return
    expected = {c.source_column for c in group.columns}
    for number, record in enumerate(read_json_records(path, json_kind(file.format), None), start=1):
        keys = set(record)
        if keys != expected:
            raise _fail(
                f"{file.path}: record {number} keys differ from the mapping: "
                f"missing {sorted(expected - keys)}, unexpected {sorted(keys - expected)}"
            )
        yield record


def _element_count(text: str) -> int | None:
    if not text or text[0] not in "[{":
        return None
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return len(value) if isinstance(value, (list, dict)) else None


def _missing_checked(cell: str | None, column: MappedColumn, where: str) -> Cell:
    """``apply_missing_code`` with an undocumented null raised as ``LoadError`` naming the place and the column.

    The message holds no cell value. A native null (``None``) is kept apart from the texts ``null``, ``NA`` and the
    empty text: only a column that documents ``SourceNull`` turns a native null into a Missing_Value.
    """
    try:
        return apply_missing_code(cell, column)
    except ValueError:
        raise _fail(
            f"{where}: column {column.source_column!r}: a null cell is not a documented missing code"
        ) from None


def _values(group: _Group, cells: Mapping[str, str | None], where: str) -> dict[str, Cell]:
    """Mapped, non-dropped columns after missing-code handling, by source column."""
    return {
        c.source_column: _missing_checked(cells[c.source_column], c, where)
        for c in group.columns
        if target_kind(c.target) != "dropped"
    }


def _shared_row(plan: _Plan, group: _Group, rec_id: str, values: Mapping[str, Cell]) -> Row:
    def get(name: str) -> Cell:
        column = group.shared.get(name)
        return values[column.source_column] if column is not None else None

    timing = group.shared.get("timing_value")
    value = get("timing_value")
    has_timing = timing is not None and value is not None
    unit = group.timing_units[timing.source_column] if has_timing and timing is not None else None
    meaning = f"{plan.dataset_id}:{timing.source_column}" if has_timing and timing is not None else None
    names = {
        name: group.shared[name].source_column for name in ORIGINAL_NAME_FIELDS if name in group.shared
    }
    cells: dict[str, Cell] = {
        "dataset_id": plan.dataset_id,
        "dataset_version": plan.version,
        "worker_id": get("worker_id"),
        "task_id": get("task_id"),
        "task_type": get("task_type"),
        "instructions_ref": get("instructions_ref"),
        "human_response": get("human_response"),
        "label_type": get("label_type"),
        "label_value": get("label_value"),
        "reason": get("reason"),
        "timing_value": value if has_timing else None,
        "timing_unit": unit,
        "timing_meaning": meaning,
        "original_record_id": rec_id,
        "original_field_names": json.dumps(names, sort_keys=True, ensure_ascii=False),
    }
    return tuple(cells[c] for c in SHARED_COLUMNS)


def _linked_rows(
    plan: _Plan, group: _Group, rec_id: str, values: Mapping[str, Cell], cells: Mapping[str, str], where: str
) -> dict[str, Row]:
    rows: dict[str, Row] = {}
    for table, (grain, names) in plan.linked.items():
        if table == MODEL_INPUT_TABLE:
            if not group.inputs:
                continue
            by_name = _input_values(group, values, cells, where, parse=True)
        else:
            mapped = group.linked.get(table)
            if mapped is None:
                continue
            by_name = {c.internal_name: values[c.source_column] for c in mapped}
        key = rec_id if grain == "record" else values[group.shared["task_id"].source_column]
        rows[table] = (plan.dataset_id, key, *(by_name.get(n) for n in names))
    return rows


def _model_rows(plan: _Plan, group: _Group, file: ScopeFile, rec_id: str, values: Mapping[str, Cell]) -> tuple[Row | None, list[Row]]:
    def fixed(name: str) -> Cell:
        column = group.evals.get(name)
        return values[column.source_column] if column is not None else None

    # One model identifier per file: used for the evaluation row and for every explanation row.
    model_id = plan.file_model_ids[file.path] if file.path in plan.file_model_ids else fixed("model_id")
    task_id = fixed("task_id")
    evaluation: Row | None = None
    if group.evals and plan.eval_columns is not None:
        extras = {n: values[c.source_column] for n, c in group.evals.items() if n not in EVAL_FIXED_TARGETS}
        head = (plan.dataset_id, rec_id, model_id, file.path, task_id)
        evaluation = (*head, *(extras.get(n) for n in plan.eval_columns[len(head):]))
    rows: list[Row] = []
    for name, column, tied_to, ref in group.expls:
        text = values[column.source_column]
        if text is None:
            continue
        origin = json.dumps({"explanation_text": column.source_column}, sort_keys=True, ensure_ascii=False)
        rows.append((plan.dataset_id, f"{rec_id}:{name}", model_id, file.path, task_id, tied_to, ref, text, origin))
    return evaluation, rows


def _link_missing(link: str, value: Cell) -> bool:
    """A worker link is missing unless the value is a Usable_Worker_ID; a task link is missing when null or blank."""
    if value is None:
        return True
    return not is_usable_worker_id(value) if link == "worker_id" else value.strip() == ""


def _check_links(group: _Group, file: ScopeFile, number: int, values: Mapping[str, Cell]) -> None:
    """Stop the load when a record lacks a required link (R8.4). The message never holds a cell value."""
    for link, source in group.required_links:
        if _link_missing(link, values[source]):
            raise _fail(
                f"{file.path}: record {number}: missing {link} link: column {source!r} is a Missing_Value, "
                "empty or whitespace-only"
            )


def _check_task_rule(group_id: str, mapped: GroupMapping, files: Sequence[ScopeFile]) -> None:
    """A ``### Task ID`` rule is checked again for a mapping built in code, and needs JSON files only."""
    rule = mapped.task_id_rule
    if rule is None:
        return
    refused = task_id_rule_problems(group_id, mapped.columns, mapped.judgement_list, rule)
    wrong = sorted(f"{f.path} ({f.format})" for f in files if f.format not in JUDGEMENT_FORMATS)
    if wrong:
        refused.append(f"group {group_id}: a Task ID rule needs json, jsonl or jsonl.gz files only; refused: " + ", ".join(wrong))
    if refused:
        raise _fail("; ".join(refused))


def _content_value(cells: Mapping[str, str | None], path: str, where: str) -> str:
    """The JSON string at ``path`` of a record whose nested cells hold compact JSON text. Names the path, never a value."""
    parts = field_path_parts(path)
    text = cells.get(str(parts[0]))
    try:
        value: Any = parse_json_text(text) if text is not None else None
    except ValueError:
        raise _fail(f"{where}: Task ID field {path!r}: column {parts[0]!r} is not JSON") from None
    for part in parts[1:]:
        if isinstance(part, int) and isinstance(value, list) and part < len(value):
            value = value[part]
        elif isinstance(part, str) and isinstance(value, dict) and part in value:
            value = value[part]
        else:
            raise _fail(f"{where}: Task ID field {path!r} is missing")
    if type(value) is not str:  # a number literal is kept as a str subclass by the reader and is refused here
        raise _fail(f"{where}: Task ID field {path!r} is not a JSON string")
    return value


def _content_task(group: _Group, cells: Mapping[str, str | None], where: str) -> str:
    rule = group.task_rule
    if rule is None:
        raise _fail(f"group {group.group_id}: no Task ID rule is declared")
    try:
        return content_task_id([_content_value(cells, path, where) for path in rule.fields])
    except ValueError:
        raise _fail(f"{where}: Task ID field {rule.fields[0]!r} is empty or whitespace-only") from None


def _route(plan: _Plan, group: _Group, file: ScopeFile, number: int, cells: Mapping[str, str]) -> _Routed:
    rec_id = f"{file.path}#{number}"
    values = _values(group, cells, f"{file.path}: record {number}")
    if group.task_rule is not None:
        values[CONTENT_TASK_SOURCE] = _content_task(group, cells, f"{file.path}: record {number}")
    _check_links(group, file, number, values)
    routed = _Routed(source_file=file.path)
    if file.format in ("json", "jsonl", "jsonl.gz"):
        for column in group.columns:
            count = _element_count(cells[column.source_column])
            if count is not None:
                routed.elements[f"{group.group_id}.{column.source_column}"] = count
    if group.makes_shared:
        routed.shared = _shared_row(plan, group, rec_id, values)
    routed.linked = _linked_rows(plan, group, rec_id, values, cells, f"{file.path}: record {number}")
    routed.evaluation, routed.explanations = _model_rows(plan, group, file, rec_id, values)
    if group.research:
        worker = values[group.shared["worker_id"].source_column]
        if worker is not None and is_usable_worker_id(worker):
            routed.research = (worker, {c.internal_name: values[c.source_column] for c in group.research})
        else:
            routed.unusable_research_key = True
    return routed


def _iter_routed(plan: _Plan, base: Path) -> Iterator[_Routed]:
    for group in plan.groups:
        for file in group.files:
            path = _raw_path(base, file.path)
            if group.judgement is not None:
                yield from _iter_judgements(plan, group, file, path)
                continue
            for number, cells in enumerate(_source_records(path, file, group), start=1):
                yield _route(plan, group, file, number, cells)


# ------------------------------------------------------------------ judgement lists


@dataclass(frozen=True)
class _JudgementRef:
    """What the pre-pass checks need from one routed entry of a Judgement_List group.

    ``position`` is None for the entry of a parent record (it carries the Task_Grain rows and the
    list case) and the zero-based element position for a judgement.
    """

    group_id: str
    file: str
    number: int  # record number of the parent in its file
    task_id: str | None
    task_field: str
    position: int | None = None
    annotation_id: str | None = None
    case: str = "list"  # parent entry only: list, empty_list, missing, null, non_list


def _blank_task_error(file: str, number: int, task_field: str) -> LoadError:
    return _fail(f"{file}: record {number}: task ID field {task_field!r} is missing, empty or whitespace-only")


def _column_values(columns: Sequence[MappedColumn], cells: Mapping[str, str | None], where: str) -> dict[str, Cell]:
    """Mapped, non-dropped columns after missing-code handling, by source column."""
    return {
        c.source_column: _missing_checked(cells[c.source_column], c, where)
        for c in columns
        if target_kind(c.target) != "dropped"
    }


def _list_case(parent: Mapping[str, Any], list_field: str) -> str:
    if list_field not in parent:
        return "missing"
    value = parent[list_field]
    if value is None:
        return "null"
    if not isinstance(value, list):
        return "non_list"
    return "list" if value else "empty_list"


def _iter_judgements(plan: _Plan, group: _Group, file: ScopeFile, path: Path) -> Iterator[_Routed]:
    for number, parent in enumerate(read_json_objects(path, json_kind(file.format), None), start=1):
        yield from _expand_parent(plan, group, file, number, parent)


def _expand_parent(
    plan: _Plan, group: _Group, file: ScopeFile, number: int, parent: Mapping[str, Any]
) -> Iterator[_Routed]:
    """One parent entry, then one routed judgement per list element in list order (design C5)."""
    judgement = group.judgement
    if judgement is None:
        raise _fail(f"group {group.group_id}: no Judgement_List is declared")
    list_field = judgement.list_field
    expected = {c.source_column for c in group.parent_columns}
    missing = sorted(expected - set(parent))
    unexpected = sorted(set(parent) - expected - {list_field})
    if missing or unexpected:
        raise _fail(
            f"{file.path}: record {number} keys differ from the mapping: missing {missing}, unexpected {unexpected}"
        )
    parent_cells = {name: cell_text(parent[name]) for name in expected}
    parent_values = _column_values(group.parent_columns, parent_cells, f"{file.path}: record {number}")
    if judgement.task_id_basis == TASK_ID_BASIS_RECORD_POSITION:
        parent_values[RECORD_POSITION_SOURCE] = derived_task_id(file.path, number)
    task_column = group.shared["task_id"]
    task_id = parent_values[task_column.source_column]
    blank = task_id is None or task_id.strip() == ""
    case = _list_case(parent, list_field)
    allowed_key = ALLOWED_CASE_KEYS.get(case)
    if allowed_key is not None and getattr(judgement, allowed_key) is None:
        raise _fail(
            f"{file.path}: record {number}: list field {list_field!r} is {CASE_DESCRIPTIONS[case]}; "
            "the mapping does not allow this case"
        )
    items: list[Any] = parent[list_field] if case in ("list", "empty_list") else []
    entry = _Routed(source_file=file.path)
    entry.judgement = _JudgementRef(group.group_id, file.path, number, task_id, task_column.source_column, case=case)
    for name, text in parent_cells.items():
        count = _element_count(text)
        if count is not None:
            entry.elements[f"{group.group_id}.{name}"] = count
    if case in ("list", "empty_list"):
        entry.elements[f"{group.group_id}.{list_field}"] = len(items)
    if task_id is not None and not blank:
        entry.linked = _task_rows(plan, group, task_id, parent_values, parent, f"{file.path}: record {number}")
    yield entry
    if task_id is None or blank:
        raise _blank_task_error(file.path, number, task_column.source_column)
    by_field = {parts[1]: c for c in group.element_columns if (parts := element_parts(c.source_column)) is not None}
    for position, element in enumerate(items):
        yield _judgement(plan, group, file, number, task_id, position, element, parent_values, by_field)


def _annotation_id(group: _Group, element: Mapping[str, Any], task_id: str, position: int, where: str) -> str:
    judgement = group.judgement
    if judgement is None or group.id_column is None or judgement.element_id_field is None:
        return derived_annotation_id(task_id, position)
    field_name = judgement.element_id_field
    text = json_id_text(element[field_name])
    if text is None:
        raise _fail(f"{where}: element ID field {field_name!r} is not a JSON string or number")
    if text.strip() == "":
        raise _fail(f"{where}: element ID field {field_name!r} is empty or whitespace-only")
    if apply_missing_code(text, group.id_column) is None:
        raise _fail(f"{where}: element ID field {field_name!r} is a documented missing code")
    return text


def _judgement(
    plan: _Plan,
    group: _Group,
    file: ScopeFile,
    number: int,
    task_id: str,
    position: int,
    element: Any,
    parent_values: Mapping[str, Cell],
    by_field: Mapping[str, MappedColumn],
) -> _Routed:
    where = f"{file.path}: record {number} (task ID {task_id!r}) element {position}"
    if not isinstance(element, dict):
        raise _fail(f"{where} is not a JSON object")
    missing = sorted(set(by_field) - set(element))
    unexpected = sorted(set(element) - set(by_field))
    if missing or unexpected:
        raise _fail(f"{where}: keys differ from the mapping: missing {missing}, unexpected {unexpected}")
    cells = {column.source_column: cell_text(element[name]) for name, column in by_field.items()}
    values = {**parent_values, **_column_values(group.element_columns, cells, where)}
    annotation_id = _annotation_id(group, element, task_id, position, where)
    routed = _Routed()
    routed.judgement = _JudgementRef(
        group.group_id, file.path, number, task_id, group.shared["task_id"].source_column,
        position=position, annotation_id=annotation_id,
    )
    for name, text in cells.items():
        count = _element_count(text)
        if count is not None:
            routed.elements[f"{group.group_id}.{name}"] = count
    if group.makes_shared:
        routed.shared = _shared_row(plan, group, annotation_id, values)
    routed.linked = _record_rows(plan, group, annotation_id, values)
    if group.research:
        worker = values[group.shared["worker_id"].source_column]
        if worker is not None and is_usable_worker_id(worker):
            routed.research = (worker, {c.internal_name: values[c.source_column] for c in group.research})
        else:
            routed.unusable_research_key = True
    return routed


def _record_rows(plan: _Plan, group: _Group, annotation_id: str, values: Mapping[str, Cell]) -> dict[str, Row]:
    """Record-grain linked rows of one judgement, keyed by its Annotation_ID."""
    rows: dict[str, Row] = {}
    for table, (grain, names) in plan.linked.items():
        mapped = group.linked.get(table)
        if grain != "record" or table == MODEL_INPUT_TABLE or mapped is None:
            continue
        by_name = {c.internal_name: values[c.source_column] for c in mapped}
        rows[table] = (plan.dataset_id, annotation_id, *(by_name.get(n) for n in names))
    return rows


def _task_rows(
    plan: _Plan, group: _Group, task_id: str, parent_values: Mapping[str, Cell], parent: Mapping[str, Any], where: str
) -> dict[str, Row]:
    """Task-grain linked rows of one parent record: one per table, whatever the number of judgements.

    The ``model_input`` table is one of them: one row per parent record keyed by ``task_id``, written
    once, with no dependence on the list (R5.18, design C5).
    """
    rows: dict[str, Row] = {}
    for table, (grain, names) in plan.linked.items():
        if table == MODEL_INPUT_TABLE:
            if grain == "task" and group.inputs:
                by_input = _input_values(group, parent_values, parent, where, parse=False)
                rows[table] = (plan.dataset_id, task_id, *(by_input.get(n) for n in names))
            continue
        mapped = group.linked.get(table)
        if grain != "task" or mapped is None:
            continue
        by_name = {c.internal_name: parent_values[c.source_column] for c in mapped}
        rows[table] = (plan.dataset_id, task_id, *(by_name.get(n) for n in names))
    return rows


@dataclass
class _JudgementState:
    """Dataset-wide identity checks across all Judgement_List groups (R9.13, design D28)."""

    bases: dict[str, str]
    tasks: dict[str, tuple[str, int]] = field(default_factory=dict)
    annotation_ids: dict[str, tuple[str, int, int]] = field(default_factory=dict)
    judged: set[str] = field(default_factory=set)
    counts: dict[str, int] = field(default_factory=lambda: dict.fromkeys(JUDGEMENT_COUNT_NAMES, 0))

    @classmethod
    def for_plan(cls, plan: _Plan) -> _JudgementState | None:
        bases = {
            g.group_id: BASIS_SOURCE if g.judgement is not None and g.judgement.element_id_field is not None else BASIS_DERIVED
            for g in plan.groups
            if g.judgement is not None
        }
        if not bases:
            return None
        if len(set(bases.values())) > 1:
            raise _fail(
                "groups with a Judgement_List use different Annotation_ID bases: "
                + ", ".join(f"{group} ({basis})" for group, basis in sorted(bases.items()))
            )
        return cls(bases)

    @property
    def basis(self) -> str:
        return next(iter(self.bases.values()))

    def observe(self, ref: _JudgementRef) -> None:
        if ref.position is None:
            self._observe_parent(ref)
        else:
            self._observe_judgement(ref)

    def _observe_parent(self, ref: _JudgementRef) -> None:
        task = ref.task_id
        if task is None or task.strip() == "":
            raise _blank_task_error(ref.file, ref.number, ref.task_field)
        first = self.tasks.get(task)
        if first is not None:
            raise _fail(
                f"{ref.file}: record {ref.number}: duplicate task ID {task!r}; first seen in {first[0]} record {first[1]}"
            )
        self.tasks[task] = (ref.file, ref.number)
        self.counts["tasks"] += 1
        counter = CASE_COUNTERS.get(ref.case)
        if counter is not None:
            self.counts[counter] += 1

    def _observe_judgement(self, ref: _JudgementRef) -> None:
        if ref.task_id is None or ref.annotation_id is None or ref.position is None:
            raise _fail(f"{ref.file}: record {ref.number}: a judgement has no task ID or Annotation_ID")
        first = self.annotation_ids.get(ref.annotation_id)
        if first is not None:
            raise _fail(
                f"{ref.file}: record {ref.number} (task ID {ref.task_id!r}) element {ref.position}: duplicate "
                f"Annotation_ID; first seen in {first[0]} record {first[1]} element {first[2]}"
            )
        self.annotation_ids[ref.annotation_id] = (ref.file, ref.number, ref.position)
        self.judged.add(ref.task_id)
        self.counts["judgements"] += 1

    def finish(self) -> None:
        """Every judgement must belong to exactly one collected parent (runs after the whole pass)."""
        orphans = sorted(self.judged - self.tasks.keys())
        if orphans:
            raise _fail(f"judgement rows whose task ID matches no parent record: {orphans[:5]!r}")


# ------------------------------------------------------------------ statistics


@dataclass
class _Stats:
    counts: dict[str, int] = field(default_factory=dict)
    elements: dict[str, int] = field(default_factory=dict)
    observed: dict[str, dict[str, dict[str | None, None]]] = field(default_factory=dict)
    judgement: _JudgementState | None = None

    def add(self, name: str, amount: int = 1) -> None:
        self.counts[name] = self.counts.get(name, 0) + amount


def _collect_stats(plan: _Plan, base: Path) -> _Stats:
    """Read every record once, route it and count; nothing is written.

    For the groups that declare a Judgement_List the same pass also runs the dataset-wide identity
    checks (blank and repeated task ID, repeated Annotation_ID, judgement without a parent, mixed
    Annotation_ID bases) and raises ``LoadError`` before any output exists (R9.13, design D28).
    """
    stats = _Stats()
    stats.judgement = _JudgementState.for_plan(plan)
    for routed in _iter_routed(plan, base):
        if routed.judgement is not None and stats.judgement is not None:
            stats.judgement.observe(routed.judgement)
        if routed.source_file:
            stats.add(f"source_rows.{routed.source_file}")
        if routed.shared is not None:
            stats.add("shared_rows")
        for table in routed.linked:
            stats.add(f"linked_rows.{table}")
        if routed.evaluation is not None:
            stats.add("model_evaluation_rows")
        stats.add("model_explanation_rows", len(routed.explanations))
        for name, count in routed.elements.items():
            stats.elements[name] = stats.elements.get(name, 0) + count
        if routed.unusable_research_key:
            stats.add("research_rows_without_usable_worker_id")
        if routed.research is not None:
            worker, fields = routed.research
            seen = stats.observed.setdefault(worker, {})
            for name, value in fields.items():
                seen.setdefault(name, {})[value] = None
    if stats.judgement is not None:
        stats.judgement.finish()
    return stats


def _research_rows(plan: _Plan, stats: _Stats, bad: Mapping[str, tuple[str, ...]]) -> list[Row]:
    rows: list[Row] = []
    for worker, fields in stats.observed.items():
        if worker in bad:
            continue
        rows.append((plan.dataset_id, worker, *(next(iter(fields[n]), None) if n in fields else None for n in plan.research_columns)))
    return rows


# ------------------------------------------------------------------ writing


def _flat(plan: _Plan, base: Path, pick: Callable[[_Routed], Iterable[Row]]) -> Iterator[Row]:
    for routed in _iter_routed(plan, base):
        yield from pick(routed)


def _checks_document(
    plan: _Plan, pin: PinFile, digests: Mapping[str, str], stats: _Stats,
    bad: Mapping[str, tuple[str, ...]], tables: Sequence[str],
) -> dict[str, object]:
    markers = {
        f"{g.group_id}.{c.internal_name}": c.marker for g in plan.groups for c in g.columns if c.marker
    }
    counts = dict(sorted(stats.counts.items()))
    counts["inconsistent_workers"] = len(bad)
    document: dict[str, object] = {
        "schema_version": SCHEMA_VERSION,
        "dataset_id": plan.dataset_id,
        "revision": {"kind": pin.revision_kind, "value": pin.revision},
        "source_files": [{"path": p, "sha256": d} for p, d in sorted(digests.items())],
        "checks": [
            {"id": "raw_files_match_pin", "status": "pass"},
            {"id": "headers_match_mapping", "status": "pass"},
            {"id": "attribute_consistency", "status": "fail" if bad else "pass"},
        ],
        "tables": sorted(tables),
        "attribute_inconsistencies": [{"worker_key": k, "fields": list(v)} for k, v in sorted(bad.items())],
        "markers": dict(sorted(markers.items())),
        "element_counts": dict(sorted(stats.elements.items())),
        "counts": counts,
    }
    if stats.judgement is not None:  # the two keys exist only for a dataset with a Judgement_List (R9.12, R9.15)
        document["annotation_id_basis"] = stats.judgement.basis
        document["judgement_counts"] = dict(stats.judgement.counts)
    bases = {
        g.group_id: TASK_ID_BASIS_RECORD_POSITION for g in plan.groups
        if g.judgement is not None and g.judgement.task_id_basis == TASK_ID_BASIS_RECORD_POSITION
    } | {g.group_id: TASK_ID_BASIS_CONTENT_HASH for g in plan.groups if g.task_rule is not None}
    if bases:  # written only for derived task IDs, so every other dataset keeps its bytes (R9.15)
        document["task_id_basis"] = dict(sorted(bases.items()))
    enabled = sorted(g.group_id for g in plan.groups if g.key_only_rows)
    if enabled:  # written only when a group opted in, so every other dataset keeps its bytes (R9.15)
        document["key_only_shared_rows"] = enabled
    declared = {
        g.group_id: {"header_row": "absent" if g.positions else "present", "required_links": [n for n, _ in g.required_links]}
        for g in plan.groups if g.records_declared
    }
    if declared:  # written only when a group declares ### Records, so every other dataset keeps its bytes
        document["records"] = dict(sorted(declared.items()))
    return document


_Job = tuple[Path, Sequence[str], Callable[[], Iterable[Row]]]


def _table_jobs(plan: _Plan, base: Path, out: Path) -> list[_Job]:
    """The table files of one load: path, columns and a function that streams the rows."""
    jobs: list[_Job] = []
    if any(g.makes_shared for g in plan.groups):
        jobs.append((out / "shared_table.csv", SHARED_COLUMNS, lambda: _flat(plan, base, lambda r: [r.shared] if r.shared else [])))
    for table, (grain, names) in plan.linked.items():
        jobs.append((out / f"linked_{table}.csv", linked_columns(grain, names),
                     lambda t=table: _flat(plan, base, lambda r: [r.linked[t]] if t in r.linked else [])))
    if plan.eval_columns is not None:
        jobs.append((out / "model_evaluation.csv", plan.eval_columns, lambda: _flat(plan, base, lambda r: [r.evaluation] if r.evaluation else [])))
    if any(g.expls for g in plan.groups):
        jobs.append((out / "model_explanation.csv", MODEL_EXPLANATION_COLUMNS, lambda: _flat(plan, base, lambda r: r.explanations)))
    return jobs


class _Outputs:
    """The files one load run writes, for a dataset with a Judgement_List.

    ``undo`` removes every file this run created and puts back every file it replaced, so a
    stopped load leaves the output folder as it found it. A file that was not written by this run
    is never removed. ``commit`` drops the saved copies.
    """

    def __init__(self) -> None:
        self._created: list[Path] = []
        self._replaced: list[tuple[Path, Path]] = []

    def write(self, dest: Path, action: Callable[[], None]) -> None:
        if dest.exists() or dest.is_symlink():
            saved = self._free_name(dest)
            os.replace(dest, saved)
            self._replaced.append((dest, saved))
        else:
            self._created.append(dest)
        action()

    @staticmethod
    def _free_name(dest: Path) -> Path:
        candidate = dest.with_name(f".{dest.name}.saved")
        number = 0
        while candidate.exists() or candidate.is_symlink():
            number += 1
            candidate = dest.with_name(f".{dest.name}.saved{number}")
        return candidate

    def undo(self) -> list[str]:
        """Remove what this run created and restore what it replaced; return names that could not be restored."""
        failed: list[str] = []
        for path in self._created:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                failed.append(path.name)
        for dest, saved in self._replaced:
            try:
                dest.unlink(missing_ok=True)
                os.replace(saved, dest)
            except OSError:
                failed.append(f"{dest.name} (recovery copy: {saved.name})")
        return failed

    def commit(self) -> None:
        for _, saved in self._replaced:
            saved.unlink(missing_ok=True)


def _write_journaled(
    plan: _Plan, base: Path, out: Path, attributes_path: Path | None, pin: PinFile,
    digests: Mapping[str, str], stats: _Stats, bad: Mapping[str, tuple[str, ...]],
) -> tuple[str, ...]:
    """Write every output of a dataset with a Judgement_List; a stop removes this run's files (R9.7, R9.13)."""
    outputs = _Outputs()
    written: list[Path] = []
    try:
        for path, columns, rows in _table_jobs(plan, base, out):
            outputs.write(path, lambda p=path, c=columns, r=rows: write_table(p, c, r()))
            written.append(path)
        if attributes_path is not None and plan.research_columns:
            attributes_path.parent.mkdir(parents=True, exist_ok=True)
            attribute_columns = ("dataset_id", "worker_id", *plan.research_columns)
            outputs.write(
                attributes_path,
                lambda: write_table(attributes_path, attribute_columns, _research_rows(plan, stats, bad)),
            )
        document = _checks_document(plan, pin, digests, stats, bad, [p.name for p in written])
        checks_path = out / "load_checks.json"
        data = (json.dumps(document, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        outputs.write(checks_path, lambda: write_bytes_atomic(checks_path, data))
        written.append(checks_path)
    except BaseException as error:
        failed = outputs.undo()
        if failed:
            error.add_note("could not restore or remove: " + ", ".join(failed))
        raise
    outputs.commit()
    return tuple(p.name for p in written)


def load_dataset(
    paths: StudyPaths,
    dataset_id: str,
    mapping: StudyMapping,
    record: DatasetRecord,
    scope: ScopeDecision,
    pin: PinFile,
    *,
    output_dir: Path | None = None,
    attributes_path: Path | None = None,
) -> LoadSummary:
    """Load one dataset into ``output_dir`` (default ``data/processed/<id>/``).

    ``attributes_path`` is the research-only file the caller chose. The loader writes it and
    never reads it. Raises ``LoadError`` and writes nothing when the plan, a raw file, a header
    or a record is wrong; a failed write removes the tables written so far in this run.
    """
    plan = _build_plan(mapping, scope, record, dataset_id)
    base = raw_root(paths, dataset_id, pin)
    digests = _verify_raw(base, plan, pin)
    stats = _collect_stats(plan, base)
    bad = check_attribute_consistency(stats.observed)
    if plan.research_columns:
        stats.counts["research_rows"] = len(stats.observed) - len(bad)  # same with or without the file
    out = output_dir if output_dir is not None else paths.data / "processed" / dataset_id
    out.mkdir(parents=True, exist_ok=True)
    if stats.judgement is not None:
        names = _write_journaled(plan, base, out, attributes_path, pin, digests, stats, bad)
        return LoadSummary(dataset_id, out, names, dict(stats.counts), bad)
    written: list[Path] = []
    extra: list[Path] = []
    try:
        for path, columns, rows in _table_jobs(plan, base, out):
            write_table(path, columns, rows())
            written.append(path)
        if attributes_path is not None and plan.research_columns:
            attributes_path.parent.mkdir(parents=True, exist_ok=True)
            write_table(attributes_path, ("dataset_id", "worker_id", *plan.research_columns), _research_rows(plan, stats, bad))
            extra.append(attributes_path)

        document = _checks_document(plan, pin, digests, stats, bad, [p.name for p in written])
        checks_path = out / "load_checks.json"
        write_bytes_atomic(checks_path, (json.dumps(document, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8"))
        written.append(checks_path)
    except BaseException:
        for path in [*written, *extra]:
            path.unlink(missing_ok=True)
        raise
    return LoadSummary(dataset_id, out, tuple(p.name for p in written), dict(stats.counts), bad)
