"""One Detector per Definition (pattern-analysis Requirement 4; Stage 5 task 5.8).

A Detector applies one of the fourteen Definitions to one worker. The decision is made by the same
Definition code as the simulator's ``satisfies`` (``simulation.patterns.CHECKS``), with every threshold
taken from the Rules_File. Each Detector returns, per worker: whether it fires, the values behind the
decision, or "unavailable" with a reason, or "insufficient data" below the minimum-data rule.

Detectors read worker records, activity events and capture status only. No module of this package
imports a ground-truth reader or names the ground-truth file. Several Detectors firing on one worker are
listed separately and never added up.
"""

from __future__ import annotations

import csv
import json
import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.activity.events import AVAILABLE_STATUSES, read_capture_status, read_events
from annotation_autopsy.simulation.patterns import (
    ACTIVITY_IDS,
    ACTIVITY_SIGNALS,
    A4_SIGNALS,
    CHECKS,
    DEFINITION_IDS,
    SimTask,
    WorkerData,
    agreement,
    least_squares_slope,
    normalise,
    parse_reason,
    population_cv,
    t3_reference,
)
from annotation_autopsy.simulation.plan import Common, Definitions
from annotation_autopsy.simulation.timing import DURATION_MEANING, GAP_MEANING, TIMING_COLUMNS

FIRES, DOES_NOT_FIRE, UNAVAILABLE, INSUFFICIENT = "fires", "does_not_fire", "unavailable", "insufficient_data"
PREDICTION_FIELDS: tuple[str, ...] = ("worker_id", "definition", "status", "values_json", "reason")
SIGNALS_NEEDED: dict[str, tuple[str, ...]] = {**ACTIVITY_SIGNALS, "A4": A4_SIGNALS}


@dataclass(frozen=True)
class DetectorResult:
    worker_id: str
    definition: str
    status: str
    values: Mapping[str, object]
    reason: str = ""

    def row(self) -> list[str]:
        return [self.worker_id, self.definition, self.status, json.dumps(self.values, sort_keys=True, separators=(",", ":")), self.reason]


def _rounded(value: float) -> float:
    return round(value, 6)


def _duration_values(definition: str, worker: WorkerData, d: Definitions, common: Common) -> dict[str, object]:
    durations = [t.duration_ms for t in worker.tasks]
    values: dict[str, object] = {"records": len(durations), "distinct_durations": len(set(durations))}
    if definition in ("T2", "T4"):
        values["cv"] = _rounded(population_cv(durations))
    if definition == "T3":
        counted = [(t.duration_ms, t3_reference(worker, t, common)) for t in worker.tasks]
        with_ref = [(x, r) for x, r in counted if r is not None]
        values["tasks_with_reference"] = len(with_ref)
        values["below_threshold"] = sum(1 for x, r in with_ref if round(1 / d.t3_threshold_factor) * x < r)
    if definition == "T4":
        slope = least_squares_slope([t.level for t in worker.tasks], [math.log(x) for x in durations])
        values["slope"] = None if slope is None else _rounded(slope)
    if definition == "T5":
        gaps = [t.gap_ms for t in worker.tasks if t.gap_ms is not None]
        others = [g for g in gaps if g < d.t5_long_gap_ms]
        values.update(long_gaps=len(gaps) - len(others), other_gaps=len(others),
                      short_gaps=sum(1 for g in others if g <= d.t5_short_gap_ms))
    return values


def _label_values(definition: str, worker: WorkerData, common: Common) -> dict[str, object]:
    labels = [t.label for t in worker.tasks]
    counts = Counter(labels)
    values: dict[str, object] = {"records": len(labels), "top_label_share": _rounded(counts.most_common(1)[0][1] / len(labels)),
                                 "distinct_labels": len(counts)}
    if definition == "L2":
        values["agreement"] = _rounded(agreement(worker, common))
    return values


def _writing_values(definition: str, worker: WorkerData, common: Common) -> dict[str, object]:
    texts = [normalise(t.reason) for t in worker.tasks]
    values: dict[str, object] = {"records": len(texts), "distinct_reasons": len(set(texts)),
                                 "top_reason_share": _rounded(Counter(texts).most_common(1)[0][1] / len(texts))}
    if definition == "W2":
        frames = {p[0] if (p := parse_reason(t.reason, common)) else "none" for t in worker.tasks}
        values["frames"] = sorted(frames)
    return values


def _activity_values(definition: str, worker: WorkerData) -> dict[str, object]:
    needed = SIGNALS_NEEDED[definition]
    available = sum(
        1 for t in worker.tasks
        if all(worker.statuses.get(t.task_id, {}).get(s) is not None and worker.statuses[t.task_id][s].status in AVAILABLE_STATUSES for s in needed)
    )
    return {"tasks": len(worker.tasks), "tasks_with_signals": available}


def _unavailable_reason(definition: str, worker: WorkerData) -> str:
    if definition == "T5" and not any(t.gap_ms is not None for t in worker.tasks):
        return "no submission gaps"
    if definition in ACTIVITY_IDS:
        if not worker.statuses:
            return "no activity capture status"
        values = _activity_values(definition, worker)
        if values["tasks_with_signals"] == 0:
            return "no task has every needed signal recorded or observed"
    return ""


def detect(definition: str, worker_id: str, worker: WorkerData, definitions: Definitions, common: Common) -> DetectorResult:
    """Apply one Detector to one worker."""
    if definition not in CHECKS:
        raise ValueError(f"unknown Definition {definition!r}")
    if len(worker.tasks) < definitions.minimum_records:
        return DetectorResult(worker_id, definition, INSUFFICIENT, {"records": len(worker.tasks)}, "fewer than the minimum Logical_Tasks")
    reason = _unavailable_reason(definition, worker)
    if reason:
        return DetectorResult(worker_id, definition, UNAVAILABLE, {"records": len(worker.tasks)}, reason)
    if definition.startswith("T"):
        values = _duration_values(definition, worker, definitions, common)
    elif definition.startswith("L"):
        values = _label_values(definition, worker, common)
    elif definition.startswith("W"):
        values = _writing_values(definition, worker, common)
    else:
        values = _activity_values(definition, worker)
    fires = CHECKS[definition](worker, definitions, common)
    return DetectorResult(worker_id, definition, FIRES if fires else DOES_NOT_FIRE, values)


def detect_all(workers: Mapping[str, WorkerData], definitions: Definitions, common: Common,
               which: Sequence[str] = DEFINITION_IDS) -> list[DetectorResult]:
    """Every Detector on every worker, sorted by worker ID then Definition; one row each, never summed."""
    return [detect(d, w, workers[w], definitions, common) for w in sorted(workers) for d in which]


def write_predictions(path: Path, results: Iterable[DetectorResult]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(PREDICTION_FIELDS)
        writer.writerows(r.row() for r in results)


# ---------------------------------------------------------------- simulated input


VALUE, _UNIT, MEANING = TIMING_COLUMNS
RECORD_COLUMNS: tuple[str, ...] = ("worker_id", "task_id", "difficulty", "label", "reason", VALUE, MEANING)


def _family(task_id: str) -> int:
    """Family of a simulated catalogue task ``SIMT-<family>-<level>``."""
    parts = task_id.split("-")
    if len(parts) != 3 or parts[0] != "SIMT":
        raise ValueError(f"{task_id!r} is not a simulated catalogue task")
    return int(parts[1])


def read_simulated_workers(folder: Path) -> dict[str, WorkerData]:
    """Workers from ``records.csv``, ``activity_events.csv`` and ``activity_capture_status.csv`` only.

    Records are stored in presentation order, so a worker's tasks keep their file order.
    """
    tasks: dict[str, dict[str, dict[str, object]]] = {}
    with (folder / "records.csv").open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        missing = [c for c in RECORD_COLUMNS if c not in (reader.fieldnames or ())]
        if missing:
            raise ValueError(f"records.csv lacks the columns {missing}")
        for row in reader:
            task = tasks.setdefault(row["worker_id"], {}).setdefault(row["task_id"], {
                "level": int(row["difficulty"]), "label": row["label"], "reason": row["reason"], "duration": None, "gap": None})
            if row[MEANING] == DURATION_MEANING:
                task["duration"] = int(row[VALUE])
            elif row[MEANING] == GAP_MEANING:
                task["gap"] = int(row[VALUE])
    events_by_task: dict[tuple[str, str], list] = {}
    for event in read_events(folder / "activity_events.csv"):
        events_by_task.setdefault(event.task, []).append(event)
    statuses_by_task: dict[tuple[str, str], dict] = {}
    for status in read_capture_status(folder / "activity_capture_status.csv"):
        statuses_by_task.setdefault(status.task, {})[status.signal] = status
    workers: dict[str, WorkerData] = {}
    for worker_id, by_task in tasks.items():
        sim = tuple(
            SimTask(task_id, _family(task_id), int(t["level"]), position, int(t["duration"]),  # type: ignore[arg-type]
                    t["gap"], str(t["label"]), str(t["reason"]))  # type: ignore[arg-type]
            for position, (task_id, t) in enumerate(by_task.items(), start=1)
        )
        workers[worker_id] = WorkerData(
            sim,
            {t.task_id: tuple(events_by_task.get((worker_id, t.task_id), ())) for t in sim},
            {t.task_id: statuses_by_task.get((worker_id, t.task_id), {}) for t in sim},
        )
    return workers
