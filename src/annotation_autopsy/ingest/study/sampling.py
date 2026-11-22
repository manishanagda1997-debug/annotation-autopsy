"""Task and worker samplers (R11, R12, R25; design C8, D5). Pure functions.

Selection reads only the Shared_Table, the Linked_Tables and the plan. It reads no Research_Only_File,
no model text, no worker score and no timing. Candidates are ordered by the SHA-256 of
``seed|label|item`` (D5) and the first planned number is taken. A stratum or group that holds too
few candidates reports a shortfall and never borrows from another.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from annotation_autopsy.ingest.study.docs import AuthorFigure, DatasetRecord, SamplingPlan
from annotation_autopsy.ingest.study.field_mapping import StudyMapping, is_demographic_name
from annotation_autopsy.ingest.study.worker_ids import VOLUME_GROUPS, VolumeGroup

Cell = str | None
EQUAL_ALLOCATION = "equal"
AUTHOR_SPLIT_FIELD = "author_split"
STRATUM_SEPARATOR = "|"
ALL_STRATUM = "all"
_RESEARCH_ONLY = "research_only"
_REASON_COLUMN = "reason"


class SplitLeakError(Exception):
    """A task of a split that is not a development split reached a development Task_Sample (R25.5)."""

    def __init__(self, task_id: str, split: str | None = None) -> None:
        self.task_id = task_id
        self.split = split
        super().__init__(f"task {task_id!r} (author split {split!r}) must not enter a development sample")


class SamplingPlanError(Exception):
    """The plan cannot be applied as written. ``problems`` holds every problem found."""

    def __init__(self, problems: Sequence[str]) -> None:
        self.problems = tuple(problems)
        super().__init__("; ".join(self.problems))


@dataclass(frozen=True)
class Table:
    """Columns and rows of a Shared_Table or Linked_Table already in memory."""

    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]


@dataclass(frozen=True)
class TaskRecord:
    """One task. ``stratum`` is None when a strata field has no value. No text is kept (R21.7)."""

    task_id: str
    stratum: str | None
    author_split: str | None
    has_human_reason: bool
    required_present: bool


@dataclass(frozen=True)
class Shortfall:
    name: str
    planned: int
    available: int


@dataclass(frozen=True)
class TaskSampleResult:
    selected: tuple[TaskRecord, ...]
    shortfalls: tuple[Shortfall, ...]
    unallocated: int
    """Part of ``sample_size`` that equal allocation could not give (remainder of the division)."""


@dataclass(frozen=True)
class SelectedWorker:
    worker_id: str
    group: VolumeGroup
    task_count: int


@dataclass(frozen=True)
class WorkerSampleResult:
    selected: tuple[SelectedWorker, ...]
    shortfalls: tuple[Shortfall, ...]


@dataclass(frozen=True)
class FinalComparisonResult:
    items: tuple[TaskRecord, ...]
    """Every task of the plan's final splits in source order. Nothing is added or removed (R25.16)."""


@dataclass(frozen=True)
class CountComparison:
    """One author figure compared with the generated count (R10.6). Reporting only."""

    author_source: str
    reported_value: int | float
    unit: str
    version: str
    definition_status: str
    generated_count: int
    matches: bool

    def to_json(self) -> dict[str, Any]:
        return {
            "author_source": self.author_source,
            "reported_value": self.reported_value,
            "unit": self.unit,
            "version": self.version,
            "definition_status": self.definition_status,
            "generated_count": self.generated_count,
            "matches": self.matches,
        }


def compare_author_counts(generated_count: int, figures: Sequence[AuthorFigure]) -> tuple[CountComparison, ...]:
    """Compare the generated count with every author figure, in record order. Never picks one, never drops one."""
    return tuple(
        CountComparison(f.author_source, f.value, f.unit, f.version, f.definition_status, generated_count, f.value == generated_count)
        for f in figures
    )


def order_key(seed: int, label: str, item: str) -> str:
    """Sort key of design D5: SHA-256 hex of ``seed|label|item``."""
    return hashlib.sha256(f"{seed}{STRATUM_SEPARATOR}{label}{STRATUM_SEPARATOR}{item}".encode()).hexdigest()


def _ordered(seed: int, label: str, items: Iterable[str]) -> list[str]:
    return sorted(items, key=lambda item: (order_key(seed, label, item), item))


# ---------------------------------------------------------------- task records


def _first_values(columns: Sequence[str], keys: Sequence[str | None], rows: Sequence[Sequence[Cell]], wanted: Iterable[str]) -> dict[str, dict[str, Cell]]:
    """For each key the first non-missing value of each wanted column that this table holds."""
    present = [(name, columns.index(name)) for name in wanted if name in columns]
    found: dict[str, dict[str, Cell]] = {}
    for key, row in zip(keys, rows, strict=True):
        if key is None:
            continue
        slot = found.setdefault(key, {})
        for name, index in present:
            if name not in slot and row[index] is not None:
                slot[name] = row[index]
    return found


def _keys(table: Table, shared: Table) -> list[str | None]:
    """Task ID of each row of ``table``: its own task_id column, else via original_record_id."""
    if "task_id" in table.columns:
        i = table.columns.index("task_id")
        return [row[i] for row in table.rows]
    if "original_record_id" in table.columns and {"original_record_id", "task_id"} <= set(shared.columns):
        owner: dict[str, str] = {}
        r, t = shared.columns.index("original_record_id"), shared.columns.index("task_id")
        for row in shared.rows:
            if row[r] is not None and row[t] is not None:
                owner.setdefault(row[r], row[t])  # type: ignore[arg-type]
        j = table.columns.index("original_record_id")
        return [owner.get(row[j]) if row[j] is not None else None for row in table.rows]
    return [None] * len(table.rows)


def build_task_records(shared: Table, linked: Mapping[str, Table], plan: SamplingPlan) -> list[TaskRecord]:
    """Every distinct task of the Shared_Table in source order, with stratum, split and reason flag."""
    task_plan = plan.task_sample
    wanted = [*task_plan.strata_fields, *task_plan.eligible_rule.require_fields, AUTHOR_SPLIT_FIELD]
    if "task_id" not in shared.columns:
        raise SamplingPlanError(["the Shared_Table has no task_id column"])
    t = shared.columns.index("task_id")
    shared_keys = [row[t] for row in shared.rows]
    values = _first_values(shared.columns, shared_keys, shared.rows, wanted)
    for name in sorted(linked):
        table = linked[name]
        for task, found in _first_values(table.columns, _keys(table, shared), table.rows, wanted).items():
            slot = values.setdefault(task, {})
            for field, value in found.items():
                slot.setdefault(field, value)
    reasons: set[str] = set()
    if _REASON_COLUMN in shared.columns:
        ri = shared.columns.index(_REASON_COLUMN)
        reasons = {k for k, row in zip(shared_keys, shared.rows, strict=True) if k is not None and row[ri] is not None and row[ri].strip() != ""}
    records: list[TaskRecord] = []
    seen: set[str] = set()
    for task in shared_keys:
        if task is None or task in seen:
            continue
        seen.add(task)
        got = values.get(task, {})
        parts = [got.get(f) for f in task_plan.strata_fields]
        stratum = ALL_STRATUM if not parts else (None if any(p is None for p in parts) else STRATUM_SEPARATOR.join(p for p in parts if p is not None))
        records.append(
            TaskRecord(
                task_id=task,
                stratum=stratum,
                author_split=got.get(AUTHOR_SPLIT_FIELD),
                has_human_reason=task in reasons,
                required_present=all(got.get(f) is not None for f in task_plan.eligible_rule.require_fields),
            )
        )
    return records


def eligible_tasks(shared: Table, linked: Mapping[str, Table], plan: SamplingPlan) -> list[TaskRecord]:
    """Tasks that hold every required field and every strata value and, when the plan names
    ``development_splits``, belong to one of them (R11.1, R25.5)."""
    dev = set(plan.task_sample.development_splits)
    return [
        r
        for r in build_task_records(shared, linked, plan)
        if r.required_present and r.stratum is not None and (not dev or r.author_split in dev)
    ]


# ---------------------------------------------------------------- task sample


def allocate(stratum_sizes: Mapping[str, int], plan: SamplingPlan) -> dict[str, int]:
    """Planned number per stratum. Only ``equal`` is applied: ``sample_size // strata`` each (R11.5)."""
    if plan.task_sample.allocation != EQUAL_ALLOCATION:
        raise SamplingPlanError([f"allocation rule {plan.task_sample.allocation!r} is not supported; only {EQUAL_ALLOCATION!r} is applied"])
    if not stratum_sizes:
        return {}
    quota = plan.task_sample.sample_size // len(stratum_sizes)
    return {name: quota for name in sorted(stratum_sizes)}


def _check_no_leak(tasks: Iterable[TaskRecord], plan: SamplingPlan) -> None:
    dev = set(plan.task_sample.development_splits)
    final = set(plan.final_comparison_sample.final_splits)
    for task in tasks:
        split = task.author_split
        if split is not None and ((dev and split not in dev) or split in final):
            raise SplitLeakError(task.task_id, split)


def draw_task_sample(tasks: Sequence[TaskRecord], plan: SamplingPlan) -> TaskSampleResult:
    """Draw the development Task_Sample from the plan's stratified rule only (R11.11).

    Raises ``SplitLeakError`` when any candidate belongs to a split outside ``development_splits``
    or inside ``final_splits``. Duplicate task IDs count once. Never borrows between strata.
    """
    _check_no_leak(tasks, plan)
    unique: dict[str, TaskRecord] = {}
    for task in tasks:
        if task.stratum is not None:
            unique.setdefault(task.task_id, task)
    strata: dict[str, list[str]] = {}
    for task in unique.values():
        strata.setdefault(task.stratum or ALL_STRATUM, []).append(task.task_id)
    planned = allocate({name: len(ids) for name, ids in strata.items()}, plan)
    seed = plan.task_sample.seed
    selected: list[TaskRecord] = []
    shortfalls: list[Shortfall] = []
    for name in sorted(strata):
        ids = _ordered(seed, name, strata[name])
        if len(ids) < planned[name]:
            shortfalls.append(Shortfall(name, planned[name], len(ids)))
        selected.extend(unique[i] for i in ids[: planned[name]])
    return TaskSampleResult(tuple(selected), tuple(shortfalls), plan.task_sample.sample_size - sum(planned.values()))


# ---------------------------------------------------------------- worker sample


def draw_worker_sample(counts: Mapping[str, int], groups: Mapping[str, VolumeGroup], plan: SamplingPlan) -> WorkerSampleResult:
    """Draw the planned number of workers per group (R12.4, R12.7). Never borrows between groups."""
    seed = plan.worker_sample.seed
    selected: list[SelectedWorker] = []
    shortfalls: list[Shortfall] = []
    for group in VOLUME_GROUPS:
        members = [w for w in counts if groups.get(w) == group]
        planned = getattr(plan.worker_sample.per_group, group)
        if len(members) < planned:
            shortfalls.append(Shortfall(group, planned, len(members)))
        selected.extend(SelectedWorker(w, group, counts[w]) for w in _ordered(seed, group, members)[:planned])
    return WorkerSampleResult(tuple(selected), tuple(shortfalls))


def tasks_of_workers(
    rows: Iterable[tuple[str | None, str | None]], workers: Iterable[str], eligible: frozenset[str]
) -> dict[str, tuple[str, ...]]:
    """All eligible tasks of each selected worker, sorted (R12.4)."""
    wanted = set(workers)
    found: dict[str, set[str]] = {w: set() for w in wanted}
    for worker, task in rows:
        if worker in wanted and task is not None and task in eligible:
            found[worker].add(task)  # type: ignore[index]
    return {w: tuple(sorted(t)) for w, t in found.items()}


# ---------------------------------------------------------------- final comparison sample


def final_comparison_items(tasks: Sequence[TaskRecord], plan: SamplingPlan) -> FinalComparisonResult:
    """Every task of the plan's ``final_splits`` in source order. Nothing is added or removed (R25.16).

    ``tasks`` are all records (``build_task_records``), not the development-eligible ones. The result
    shares no item with a development sample because ``draw_task_sample`` refuses these splits.
    """
    final = plan.final_comparison_sample
    if not final.enabled:
        return FinalComparisonResult(())
    splits = set(final.final_splits)
    return FinalComparisonResult(tuple(t for t in tasks if t.author_split in splits))


# ---------------------------------------------------------------- plan against mapping


def validate_plan_against_mapping(plan: SamplingPlan, mapping: StudyMapping, record: DatasetRecord) -> None:
    """Refuse a plan whose strata or required fields are forbidden, research-only, demographic or unmapped (R11.2, R25.9)."""
    problems: list[str] = []
    for name, owner in (("mapping", mapping.dataset_id), ("Dataset_Record", record.dataset_id)):
        if owner != plan.dataset_id:
            problems.append(f"plan dataset {plan.dataset_id!r} differs from the {name} dataset {owner!r}")
    classes: dict[str, set[str]] = {}
    for group in mapping.groups.values():
        for column in group.columns:
            names = {column.internal_name, column.target.partition(".")[2]} - {""}
            for n in names:
                classes.setdefault(n, set()).add(column.field_class)
    forbidden = set(record.strata_forbidden)
    task = plan.task_sample
    for field in dict.fromkeys(task.strata_fields):
        if field in forbidden:
            problems.append(f"stratum field {field!r} is forbidden by the Dataset_Record")
        if is_demographic_name(field, frozenset()):
            problems.append(f"stratum field {field!r} is a demographic field")
    for field in dict.fromkeys([*task.strata_fields, *task.eligible_rule.require_fields]):
        if field not in classes:
            problems.append(f"field {field!r} is not in the Field_Mapping")
        elif _RESEARCH_ONLY in classes[field]:
            problems.append(f"field {field!r} is research-only and cannot select tasks")
    if problems:
        raise SamplingPlanError(problems)
