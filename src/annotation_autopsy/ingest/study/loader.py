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

* A mapping group is one Scope_Decision group. A group yields Shared_Table rows only when it has
  a ``shared.*`` target other than ``shared.worker_id`` and ``shared.task_id``; those two alone
  serve as the key of research-only rows (annotator table) or of a task-grain linked table.
* A group with ``model_eval.*`` or ``model_expl.*`` targets has no ``shared.*`` target at all.
* ``model_expl.task_comment`` is tied to the task; ``model_expl.response_<ref>`` is tied to the
  response ``<ref>``. Any other explanation target is refused.
* ``model_input.<field>`` columns go to the record-grain linked table ``model_input``.
* The research-only file is written to the path the caller gives and is never read here.
* JSON records are read from the top-level list (the Scope_Decision has no record path).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from annotation_autopsy.ingest.fileio import sha256_file, write_bytes_atomic
from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.classes import derived_target_forbidden, target_kind, target_table
from annotation_autopsy.ingest.study.docs import DatasetRecord, PinFile, ScopeDecision, ScopeFile
from annotation_autopsy.ingest.study.field_mapping import (
    GroupMapping,
    MappedColumn,
    StudyMapping,
    apply_missing_code,
    check_columns,
)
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
from annotation_autopsy.ingest.study.tabular import read_header_line, read_json_records, read_records
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id

SCHEMA_VERSION = 1
TABULAR_FORMATS: tuple[str, ...] = ("csv", "tsv", "jsonl", "json")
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
MODEL_GROUP_ID = "model_evaluation"

Row = tuple[Cell, ...]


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


@dataclass(frozen=True)
class _Plan:
    dataset_id: str
    version: str
    groups: tuple[_Group, ...]
    linked: Mapping[str, tuple[str, tuple[str, ...]]]
    eval_columns: tuple[str, ...] | None
    research_columns: tuple[str, ...]
    task_grain_groups: frozenset[tuple[str, str]]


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


def _build_group(group_id: str, columns: Sequence[MappedColumn], files: Sequence[ScopeFile], record: DatasetRecord) -> _Group:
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
            _unique_field(inputs, name, column, group_id)
        elif kind == "research":
            research.append(column)
    is_model = bool(evals or expls) or group_id == MODEL_GROUP_ID
    if is_model and shared:
        raise _fail(f"group {group_id}: a model evaluation group cannot have shared.* targets")
    if research and "worker_id" not in shared:
        raise _fail(f"group {group_id}: research-only columns need a shared.worker_id column to key them")
    makes_shared = any(name not in KEY_ONLY_FIELDS for name in shared)
    return _Group(
        group_id, tuple(files), tuple(columns), shared,
        {t: tuple(c) for t, c in linked.items()}, evals, tuple(expls), inputs, tuple(research),
        makes_shared, units,
    )


def _build_plan(mapping: StudyMapping, scope: ScopeDecision, record: DatasetRecord, dataset_id: str) -> _Plan:
    if mapping.dataset_id != dataset_id or record.dataset_id != dataset_id:
        raise _fail("mapping, Dataset_Record and requested dataset do not name the same dataset")
    collected = [f for f in scope.files if f.role == "collect" and f.format in TABULAR_FORMATS]
    unmapped = sorted({f.path for f in collected if f.group not in mapping.groups})
    if unmapped:
        raise _fail("collected files in a group without a mapping: " + ", ".join(unmapped))
    groups: list[_Group] = []
    for group_id, mapped in mapping.groups.items():
        files = [f for f in collected if f.group == group_id]
        if not files:
            raise _fail(f"mapping group {group_id!r} has no collected tabular file in the Scope_Decision")
        groups.append(_build_group(group_id, mapped.columns, files, record))
    linked = _linked_schema(mapping, groups)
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
    return _Plan(
        dataset_id, record.revision, tuple(groups), linked,
        model_evaluation_columns(eval_names) if any(g.evals for g in groups) else None,
        tuple(research), task_grain,
    )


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
        schema[MODEL_INPUT_TABLE] = ("record", tuple(inputs))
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
        header = _check_header(path, file, group)
        for record in read_records(path, header, delimiter):
            yield dict(zip(header, record, strict=True))
        return
    expected = {c.source_column for c in group.columns}
    kind = "json" if file.format == "json" else "jsonl"
    for number, record in enumerate(read_json_records(path, kind, None), start=1):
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


def _values(group: _Group, cells: Mapping[str, str]) -> dict[str, Cell]:
    """Mapped, non-dropped columns after missing-code handling, by source column."""
    return {
        c.source_column: apply_missing_code(cells[c.source_column], c)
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


def _linked_rows(plan: _Plan, group: _Group, rec_id: str, values: Mapping[str, Cell]) -> dict[str, Row]:
    rows: dict[str, Row] = {}
    for table, (grain, names) in plan.linked.items():
        if table == MODEL_INPUT_TABLE:
            if not group.inputs:
                continue
            by_name = {n: values[c.source_column] for n, c in group.inputs.items()}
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

    model_id, task_id = fixed("model_id"), fixed("task_id")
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


def _route(plan: _Plan, group: _Group, file: ScopeFile, number: int, cells: Mapping[str, str]) -> _Routed:
    rec_id = f"{file.path}#{number}"
    values = _values(group, cells)
    routed = _Routed(source_file=file.path)
    if file.format in ("json", "jsonl"):
        for column in group.columns:
            count = _element_count(cells[column.source_column])
            if count is not None:
                routed.elements[f"{group.group_id}.{column.source_column}"] = count
    if group.makes_shared:
        routed.shared = _shared_row(plan, group, rec_id, values)
    routed.linked = _linked_rows(plan, group, rec_id, values)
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
            for number, cells in enumerate(_source_records(path, file, group), start=1):
                yield _route(plan, group, file, number, cells)


# ------------------------------------------------------------------ statistics


@dataclass
class _Stats:
    counts: dict[str, int] = field(default_factory=dict)
    elements: dict[str, int] = field(default_factory=dict)
    observed: dict[str, dict[str, dict[str | None, None]]] = field(default_factory=dict)

    def add(self, name: str, amount: int = 1) -> None:
        self.counts[name] = self.counts.get(name, 0) + amount


def _collect_stats(plan: _Plan, base: Path) -> _Stats:
    stats = _Stats()
    for routed in _iter_routed(plan, base):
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
    return {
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
    # Temporary guard (task 9.7, step 2): loading a Judgement_List comes in step 3. Runs before any output is created.
    declared = sorted(g.group_id for g in mapping.groups.values() if g.judgement_list is not None)
    if declared:
        raise _fail("Judgement_List loading is not implemented yet; declared in group(s): " + ", ".join(declared))
    plan = _build_plan(mapping, scope, record, dataset_id)
    base = raw_root(paths, dataset_id, pin)
    digests = _verify_raw(base, plan, pin)
    stats = _collect_stats(plan, base)
    bad = check_attribute_consistency(stats.observed)
    if plan.research_columns:
        stats.counts["research_rows"] = len(stats.observed) - len(bad)  # same with or without the file
    out = output_dir if output_dir is not None else paths.data / "processed" / dataset_id
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    extra: list[Path] = []
    try:
        jobs: list[tuple[Path, Sequence[str], Callable[[], Iterable[Row]]]] = []
        if any(g.makes_shared for g in plan.groups):
            jobs.append((out / "shared_table.csv", SHARED_COLUMNS, lambda: _flat(plan, base, lambda r: [r.shared] if r.shared else [])))
        for table, (grain, names) in plan.linked.items():
            jobs.append((out / f"linked_{table}.csv", linked_columns(grain, names),
                         lambda t=table: _flat(plan, base, lambda r: [r.linked[t]] if t in r.linked else [])))
        if plan.eval_columns is not None:
            jobs.append((out / "model_evaluation.csv", plan.eval_columns, lambda: _flat(plan, base, lambda r: [r.evaluation] if r.evaluation else [])))
        if any(g.expls for g in plan.groups):
            jobs.append((out / "model_explanation.csv", MODEL_EXPLANATION_COLUMNS, lambda: _flat(plan, base, lambda r: r.explanations)))
        for path, columns, rows in jobs:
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
