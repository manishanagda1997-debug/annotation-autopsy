"""Simulated group generation (Simulation_Plan v1 sections 3, 12, 15, 16 and 18; study task 24.5).

``generate_group(plan, group)`` builds the 264 simulated workers of one group from the plan alone: no
real data is read and no AI is called. Each worker is generated dimension by dimension, then the guard
of section 16 checks all fourteen definitions; on a mismatch only the offending dimension is redrawn,
up to 20 retries per worker. Output is written only under ``data/simulated/generated/<group>/``.
"""

from __future__ import annotations

import csv
import json
import tempfile
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.activity.events import ActivityEvent, CaptureStatus, write_capture_status, write_events
from annotation_autopsy.patterns.freeze import FreezeError, check_evaluation_step
from annotation_autopsy.simulation.activity import capture_status, task_events
from annotation_autopsy.simulation.context import DIMENSIONS, GenerationError, WorkerContext
from annotation_autopsy.simulation.labels import generate_labels
from annotation_autopsy.simulation.patterns import DIMENSION_OF, SimTask, WorkerData, met_definitions
from annotation_autopsy.simulation.plan import GROUPS, SimulationPlan
from annotation_autopsy.simulation.rng import sha256_order, sha256_pick, stream_key_text
from annotation_autopsy.simulation.timing import (
    DURATION_MEANING,
    GAP_MEANING,
    TIMING_COLUMNS,
    DurationModel,
    GapModel,
    timing_kind,
)
from annotation_autopsy.simulation.writing import generate_reasons

GENERATED_ROOT = Path("data") / "simulated" / "generated"
# Pattern-analysis decisions P4 and P10: no evaluation record is written before the Stage 5 freeze. Until
# task 5.11 builds the Freeze_Record checks, the gate is the record's presence; 5.11 replaces it with them.
RECORD_FIELDS: tuple[str, ...] = ("dataset_id", "worker_id", "is_simulated", "task_id", "difficulty", "label", "reason", *TIMING_COLUMNS)
VALUE_FIELD, UNIT_FIELD, MEANING_FIELD = TIMING_COLUMNS
GROUND_TRUTH_FIELDS: tuple[str, ...] = ("worker_id", "group", "signals", "pattern_id", "params_json")
ACTIVITY_BLOCKS: frozenset[str] = frozenset({"A1", "A2", "A3", "A4", "C7", "C8", "C9", "C10", "H10", "H11", "H12", "K9", "K10", "K11"})


class SimulatedRecordError(ValueError):
    """A simulated record file breaks the record format."""


@dataclass(frozen=True)
class SimulatedWorker:
    worker_id: str
    slot_key: str
    block: str
    data: WorkerData
    params: dict[str, object]
    retries: dict[str, int]


@dataclass(frozen=True)
class SimulatedGroup:
    group: str
    workers: tuple[SimulatedWorker, ...]


# ---------------------------------------------------------------- roster and tasks


def slot_keys(plan: SimulationPlan) -> list[tuple[str, str]]:
    """(slot key, block) for every roster slot, in plan order."""
    return [(f"{b.block}-{i:02d}", b.block) for b in plan.common.roster for i in range(1, b.workers + 1)]


def public_ids(plan: SimulationPlan, group: str) -> dict[str, str]:
    """Slot key → public ``SIM-`` ID: the 184 original slots first, then the 80 activity slots (section 3.1)."""
    seed, prefix = plan.seed(group), plan.common.worker_id_prefix[group]  # type: ignore[index]
    slots = [key for key, block in slot_keys(plan)]
    activity = [key for key, block in slot_keys(plan) if block in ACTIVITY_BLOCKS]
    original = [key for key in slots if key not in activity]
    if len(original) != plan.common.original_slots:
        raise GenerationError("the roster does not hold the planned number of original slots")

    def ordered(keys: list[str]) -> list[str]:
        return sorted(keys, key=lambda k: sha256_order(stream_key_text(seed, "roster_order", k, 0), [""])[0] + stream_key_text(seed, "roster_order", k, 0))

    ranked = sorted(original, key=lambda k: _roster_rank(seed, k)) + sorted(activity, key=lambda k: _roster_rank(seed, k))
    del ordered
    return {key: f"{prefix}{number:04d}" for number, key in enumerate(ranked, start=1)}


def _roster_rank(seed: int, slot_key: str) -> str:
    import hashlib

    return hashlib.sha256(stream_key_text(seed, "roster_order", slot_key, 0).encode("utf-8")).hexdigest()


def task_list(ctx: WorkerContext) -> list[tuple[str, int, int]]:
    """(task ID, family, level) in presentation order (structure streams only)."""
    common = ctx.common
    families = [f"{f:02d}" for f in range(1, common.families + 1)]
    if ctx.block == "H3":
        label = sha256_order(ctx.key_text("task_choice", 0, None), common.labels)[0]
        chosen = [(f, lv) for lv in range(1, common.levels + 1) for f in range(1, common.families + 1) if common.labels[(f - 1) % 4] == label]
    elif ctx.block == "H4":
        return _h4_tasks(ctx)
    else:
        chosen = [(int(f), lv) for lv in range(1, common.levels + 1)
                  for f in sha256_pick(ctx.key_text("task_choice", lv, None), families, common.families_per_level)]
    ids = {_task_id(f, lv): (f, lv) for f, lv in chosen}
    order = sha256_order(ctx.key_text("task_order", 0, None), sorted(ids))
    return [(t, ids[t][0], ids[t][1]) for t in order]


def _task_id(family: int, level: int) -> str:
    return f"SIMT-{family:02d}-{level}"


def _h4_tasks(ctx: WorkerContext) -> list[tuple[str, int, int]]:
    """Two of the three families of each reference label at every level, ordered so the labels cycle."""
    common = ctx.common
    by_label: dict[str, list[str]] = {label: [] for label in common.labels}
    for level in range(1, common.levels + 1):
        key = ctx.key_text("task_choice", level, None)
        for index, label in enumerate(common.labels):
            fams = [f"{f:02d}" for f in range(1, common.families + 1) if (f - 1) % 4 == index]
            by_label[label] += [_task_id(int(f), level) for f in sha256_pick(f"{key}|{label}", fams, 2)]
    order_key = ctx.key_text("task_order", 0, None)
    lists = [sha256_order(f"{order_key}|{label}", by_label[label]) for label in common.labels]
    out = []
    for i in range(len(lists[0])):
        for tasks in lists:
            task_id = tasks[i]
            out.append((task_id, int(task_id[5:7]), int(task_id[-1])))
    return out


# ---------------------------------------------------------------- one worker


def _build(ctx: WorkerContext, worker_id: str, tasks: Sequence[tuple[str, int, int]]) -> tuple[WorkerData, dict[str, object]]:
    durations = DurationModel(ctx)
    gaps = GapModel(ctx, timing_kind(ctx))
    labels, label_params = generate_labels(ctx, tasks)
    reasons, writing_params = generate_reasons(ctx, labels)
    sim_tasks, events, statuses = [], {}, {}
    for position, ((task_id, family, level), label, reason) in enumerate(zip(tasks, labels, reasons), start=1):
        duration = durations.duration(task_id, level)
        gap = gaps.gap(position, duration) if position > 1 else None
        sim_tasks.append(SimTask(task_id, family, level, position, duration, gap, label, reason))
        task_activity = task_events(ctx, worker_id, task_id, duration, reason)
        events[task_id] = tuple(task_activity)
        statuses[task_id] = {s.signal: s for s in capture_status(worker_id, task_id, task_activity)}
    params: dict[str, object] = {"speed": durations.speed, "constant": durations.constant, **label_params, **writing_params}
    if gaps.batched:
        params["batch_size"] = gaps.batch_size
    return WorkerData(tuple(sim_tasks), events, statuses), params


def generate_worker(plan: SimulationPlan, group: str, slot_key: str, block: str, worker_id: str) -> SimulatedWorker:
    """One worker, with the definition guard of section 16."""
    ctx = WorkerContext(plan.seed(group), group, slot_key, block, plan.common, plan.groups[group])  # type: ignore[index]
    tasks = task_list(ctx)
    expected = set(plan.common.signals[block])
    retries = {d: 0 for d in DIMENSIONS}
    while True:
        data, params = _build(ctx, worker_id, tasks)
        met = set(met_definitions(data, plan.common))
        wrong = sorted(met ^ expected)
        if not wrong:
            return SimulatedWorker(worker_id, slot_key, block, data, params, retries)
        if sum(retries.values()) >= plan.common.max_retries_per_worker:
            raise GenerationError(f"{slot_key}: definitions {wrong} still mismatch after {sum(retries.values())} retries")
        for dimension in sorted({DIMENSION_OF[d] for d in wrong}, key=DIMENSIONS.index):
            retries[dimension] += 1
            ctx.salts[dimension] += 1


def generate_group(plan: SimulationPlan, group: str, only_blocks: Sequence[str] | None = None, per_block: int | None = None) -> SimulatedGroup:
    """Every worker of ``group``; ``only_blocks`` and ``per_block`` limit a representative run."""
    if group not in GROUPS:
        raise GenerationError(f"unknown group {group!r}")
    ids = public_ids(plan, group)
    counts: dict[str, int] = {}
    workers = []
    for slot_key, block in slot_keys(plan):
        if only_blocks is not None and block not in only_blocks:
            continue
        counts[block] = counts.get(block, 0) + 1
        if per_block is not None and counts[block] > per_block:
            continue
        workers.append(generate_worker(plan, group, slot_key, block, ids[slot_key]))
    return SimulatedGroup(group, tuple(sorted(workers, key=lambda w: w.worker_id)))


# ---------------------------------------------------------------- output


def _record_rows(plan: SimulationPlan, worker: SimulatedWorker) -> list[list[str]]:
    rows = []
    for task in worker.data.tasks:
        base = [plan.dataset_name, worker.worker_id, "true", task.task_id, str(task.level), task.label, task.reason]
        rows.append([*base, str(task.duration_ms), "ms", DURATION_MEANING])
        if task.gap_ms is not None:
            rows.append([*base, str(task.gap_ms), "ms", GAP_MEANING])
    return rows


def ground_truth_rows(group: SimulatedGroup, plan: SimulationPlan) -> list[list[str]]:
    rows = []
    for worker in group.workers:
        params = {**worker.params, "slot_key": worker.slot_key, "retries": worker.retries}
        rows.append([worker.worker_id, group.group, ";".join(plan.common.signals[worker.block]), worker.block,
                     json.dumps(params, sort_keys=True, separators=(",", ":"))])
    return rows


class BeforeFreezeError(GenerationError):
    """The evaluation group was to be written before the Stage 5 freeze."""


def check_evaluation_allowed(root: Path, group: str) -> None:
    """Refuse the evaluation group below ``root`` unless the Freeze_Record checks pass (decisions P4 and P10).

    The checks are those every evaluation step runs (``patterns.freeze.check_evaluation_step``): the record
    exists, no frozen item changed, went missing or was added, and every earlier Evaluation_Record line holds.
    """
    if group != "evaluation":
        return
    try:
        check_evaluation_step(root)
    except FreezeError as error:
        raise BeforeFreezeError(f"the evaluation group is generated only after the Stage 5 freeze: {error}") from error


def write_group(plan: SimulationPlan, group: SimulatedGroup, root: Path) -> Path:
    """Write the four files under ``<root>/data/simulated/generated/<group>/`` and nowhere else.

    The evaluation group is refused before anything is written unless the Freeze_Record checks pass.
    """
    check_evaluation_allowed(root, group.group)
    folder = root / GENERATED_ROOT / group.group
    folder.mkdir(parents=True, exist_ok=True)
    _write_files(plan, group, folder)
    return folder


def group_bytes(plan: SimulationPlan, group: SimulatedGroup) -> dict[str, bytes]:
    """The exact bytes ``write_group`` writes for ``group``, made in an OS temporary folder outside the repository.

    The evaluation step compares them with the files on disk before it predicts (design section 5).
    """
    with tempfile.TemporaryDirectory(prefix="simulated_group_") as temporary:
        folder = Path(temporary)
        _write_files(plan, group, folder)
        return {path.name: path.read_bytes() for path in sorted(folder.iterdir())}


def _write_files(plan: SimulationPlan, group: SimulatedGroup, folder: Path) -> None:
    _write_csv(folder / "records.csv", RECORD_FIELDS, [r for w in group.workers for r in _record_rows(plan, w)])
    _write_csv(folder / "ground_truth.csv", GROUND_TRUTH_FIELDS, ground_truth_rows(group, plan))
    events: list[ActivityEvent] = [e for w in group.workers for t in w.data.tasks for e in w.data.events[t.task_id]]
    statuses: list[CaptureStatus] = [s for w in group.workers for t in w.data.tasks for s in w.data.statuses[t.task_id].values()]
    write_events(folder / "activity_events.csv", events)
    write_capture_status(folder / "activity_capture_status.csv", statuses)


def _write_csv(path: Path, header: Sequence[str], rows: Sequence[Sequence[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


def read_simulated_records(path: Path) -> list[dict[str, str]]:
    """Read ``records.csv``; refuse any row that is not fully labelled as simulated."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != RECORD_FIELDS:
            raise SimulatedRecordError(f"{path.name}: the columns are not the simulated record columns")
        rows = list(reader)
    for number, row in enumerate(rows, start=2):
        if row["is_simulated"] != "true" or not row["worker_id"].startswith("SIM-") or not row["dataset_id"].startswith("simulated_"):
            raise SimulatedRecordError(f"{path.name} line {number}: a record lacks the simulated labels")
        if row[MEANING_FIELD] not in (DURATION_MEANING, GAP_MEANING) or row[UNIT_FIELD] != "ms":
            raise SimulatedRecordError(f"{path.name} line {number}: unknown timing meaning or unit")
    return rows


# ---------------------------------------------------------------- retry report


def render_retry_table(plan: SimulationPlan, ground_truth: Sequence[Sequence[str]]) -> str:
    """Section 16.2: one row per block (zeros included), then the per-worker retries by dimension."""
    by_block: dict[str, list[dict[str, int]]] = {b.block: [] for b in plan.common.roster}
    per_worker: list[str] = []
    for worker_id, _group, _signals, block, params_json in ground_truth:
        params = json.loads(params_json)
        retries = params["retries"]
        by_block[block].append(retries)
        if sum(retries.values()):
            per_worker.append(f"{params['slot_key']} ({worker_id}): " + ", ".join(f"{d} {retries[d]}" for d in DIMENSIONS))
    lines = ["block | workers | with retry | total | max | " + " | ".join(DIMENSIONS)]
    for block, rows in by_block.items():
        totals = [sum(r.values()) for r in rows]
        dims = [str(sum(r[d] for r in rows)) for d in DIMENSIONS]
        lines.append(" | ".join([block, str(len(rows)), str(sum(1 for t in totals if t)), str(sum(totals)), str(max(totals, default=0)), *dims]))
    lines.append("workers with retries: " + ("none" if not per_worker else ""))
    lines.extend(per_worker)
    return "\n".join(lines) + "\n"
