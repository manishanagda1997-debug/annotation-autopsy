"""Real-dataset adapters and the data check (pattern-analysis design section 4; Requirement 6; task 5.9).

Each adapter builds Logical_Tasks only from the files and columns of design section 4. The data check
confirms every named file and column and the uniqueness of each Logical_Task key, and stops with an
error naming the file and column otherwise; a mismatch goes to the owner as a spec change and is never
resolved by guessing a column. Only the Development_Group of a dataset is read before the freeze.

The Logical_Tasks are turned into the same worker structure the simulator uses, so every Detector runs
the same Definition code. A worker's view per dimension holds only what that dimension may read: timing
(durations, gaps, order), labels (in order) or text. No output of this module holds a worker ID.
"""

from __future__ import annotations

import csv
import json
import statistics
import sys
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from annotation_autopsy.ingest.study.timing import TIMING_FIELDS
from annotation_autopsy.simulation.patterns import ACTIVITY_IDS, DEFINITION_IDS, SimTask, WorkerData

DATASETS: tuple[str, ...] = ("dices350", "judgmentbench", "goemotions", "measuring_hate_speech", "crowdspeech", "privacyalign")
PROCESSED = Path("data") / "processed"
# The Shared_Table timing columns, named once by the study timing registry (design D15).
TIMING_VALUE, TIMING_UNIT, _TIMING_MEANING = TIMING_FIELDS
T3_MIN_DURATIONS = 3
APPLICABLE: dict[str, frozenset[str]] = {
    "dices350": frozenset({"T1", "T2", "T3", "T5", "L1", "L3"}),
    "judgmentbench": frozenset({"T1", "T2", "T3", "L1", "L3"}),
    "goemotions": frozenset({"L1"}),
    "measuring_hate_speech": frozenset({"L1"}),
    "crowdspeech": frozenset({"W1"}),
    "privacyalign": frozenset(),
}
NOT_APPLICABLE_REASON: dict[str, str] = {
    "T4": "no task difficulty level",
    "L2": "no family reference label",
    "W2": "no frame structure in the text",
    **{a: "no recorded worker activity in any real dataset" for a in ACTIVITY_IDS},
}
DATASET_REASON: dict[str, dict[str, str]] = {
    "dices350": {"W1": "no free-text reason per task"},
    "judgmentbench": {"T5": "no submission timestamps; annotation_order is an order, never a timestamp", "W1": "no free-text reason per task"},
    "goemotions": {"T1": "no durations", "T2": "no durations", "T3": "no durations", "T5": "no timestamps",
                   "L3": "no presentation order", "W1": "no free-text reason per task"},
    "measuring_hate_speech": {"T1": "no durations", "T2": "no durations", "T3": "no durations", "T5": "no timestamps",
                              "L3": "no presentation order", "W1": "no free-text reason per task"},
    "crowdspeech": {"T1": "no durations", "T2": "no durations", "T3": "no durations", "T5": "no timestamps",
                    "L1": "no label", "L3": "no label", "W1": ""},
}
PRIVACYALIGN_REASON = "worker-level pattern analysis is unavailable: the release has no worker IDs"


class DataCheckError(ValueError):
    """A file or column of design section 4 is missing, or a Logical_Task key is not unique."""


@dataclass
class RealData:
    """One dataset's Development_Group, one worker view per dimension, and the T3 inputs."""

    dataset_id: str
    views: dict[str, dict[str, WorkerData]] = field(default_factory=dict)
    cohort_of: dict[str, str] | None = None
    t3_keys: dict[str, dict[str, str]] = field(default_factory=dict)
    t3_references: dict[str, int] = field(default_factory=dict)


def applicability() -> dict[str, dict[str, dict[str, str]]]:
    """The Applicability_Record: for each dataset and Definition, applicable or not, with the reason."""
    record: dict[str, dict[str, dict[str, str]]] = {}
    for dataset in DATASETS:
        rows = {}
        for definition in DEFINITION_IDS:
            if dataset == "privacyalign":
                rows[definition] = {"status": "not applicable", "reason": PRIVACYALIGN_REASON}
            elif definition in APPLICABLE[dataset]:
                rows[definition] = {"status": "applicable", "reason": ""}
            else:
                reason = NOT_APPLICABLE_REASON.get(definition) or DATASET_REASON[dataset].get(definition, "")
                rows[definition] = {"status": "not applicable", "reason": reason}
        record[dataset] = rows
    return record


# ---------------------------------------------------------------- reading


def read_rows(path: Path, columns: Sequence[str]) -> list[dict[str, str]]:
    """Rows of a processed CSV; stops naming the file and the first missing column."""
    if not path.is_file():
        raise DataCheckError(f"{path.as_posix()}: the file is missing")
    csv.field_size_limit(sys.maxsize)
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        for column in columns:
            if column not in (reader.fieldnames or ()):
                raise DataCheckError(f"{path.as_posix()}: the column {column!r} is missing")
        return list(reader)


def unique_key(rows: Iterable[Sequence[str]], path: Path, key: str) -> None:
    """Stop, naming the file and the key columns, when a Logical_Task key is empty in any part or repeats."""
    seen: set[tuple[str, ...]] = set()
    for values in rows:
        if any(not value.strip() for value in values):
            raise DataCheckError(f"{path.as_posix()}: the Logical_Task key {key} is empty in a row")
        if tuple(values) in seen:
            raise DataCheckError(f"{path.as_posix()}: the Logical_Task key {key} is not unique")
        seen.add(tuple(values))


SPLIT_GROUPS: dict[str, tuple[str, ...]] = {"development": ("development",), "evaluation": ("evaluation",), "all": ("development", "evaluation")}


def split_workers(path: Path, group: str = "development") -> set[str]:
    """Worker IDs of one group of a committed worker split (all volume groups or cohorts).

    ``development`` is read before the freeze; ``evaluation`` and ``all`` (for the fairness check) only after it,
    which the evaluation and fairness scripts enforce.
    """
    if not path.is_file():
        raise DataCheckError(f"{path.as_posix()}: the worker split is missing")
    groups = json.loads(path.read_text(encoding="utf-8"))["groups"]
    parts = SPLIT_GROUPS[group]
    if "development" in groups:
        return {worker for part in parts for worker in groups[part]}
    return {worker for g in groups.values() for part in parts for worker in g[part]}


def development_workers(path: Path) -> set[str]:
    return split_workers(path, "development")


def _worker(tasks: list[SimTask]) -> WorkerData:
    return WorkerData(tuple(SimTask(t.task_id, 0, 0, i, t.duration_ms, t.gap_ms, t.label, t.reason) for i, t in enumerate(tasks, start=1)))


def _task(lt: str, duration: int | None = None, gap: int | None = None, label: str = "", reason: str = "") -> SimTask:
    return SimTask(lt, 0, 0, 0, duration, gap, label, reason)  # type: ignore[arg-type]


# ---------------------------------------------------------------- datasets


def load_dices(root: Path, group: str = "development") -> RealData:
    path = root / PROCESSED / "dices350_operational.csv"
    rows = read_rows(path, ("rater_id", "conversation_id", "answer_time_ms", "answer_timestamp", "q_overall"))
    unique_key(((r["rater_id"], r["conversation_id"]) for r in rows), path, "(rater_id, conversation_id)")
    development = split_workers(root / "data" / "cohorts" / "dices350_worker_split.json", group)
    cohorts = json.loads((root / "data" / "cohorts" / "dices350_cohorts.json").read_text(encoding="utf-8"))["cohorts"]
    cohort_of = {w: name for name in ("retained_104", "removed_19") for w in cohorts[name] if w in development}
    by_worker: dict[str, list[dict[str, str]]] = {}
    for row in rows:
        if row["rater_id"] in development:
            if not row["answer_time_ms"].isdigit() or not row["answer_timestamp"].isdigit():
                raise DataCheckError(f"{path.as_posix()}: answer_time_ms or answer_timestamp is not a whole number")
            by_worker.setdefault(row["rater_id"], []).append(row)
    data = RealData("dices350", cohort_of=cohort_of)
    timing, labels = {}, {}
    for worker, items in by_worker.items():
        items.sort(key=lambda r: (int(r["answer_timestamp"]), r["conversation_id"]))
        tasks, previous = [], None
        for row in items:
            stamp = int(row["answer_timestamp"])
            gap = None if previous is None else (stamp - previous) * 1000
            tasks.append(_task(row["conversation_id"], int(row["answer_time_ms"]), gap, row["q_overall"]))
            previous = stamp
        timing[worker] = labels[worker] = _worker(tasks)
        data.t3_keys[worker] = {row["conversation_id"]: row["conversation_id"] for row in items}
    data.views = {"timing": timing, "label": labels}
    return data


def _judgmentbench_rows(root: Path) -> tuple[list[dict[str, str]], dict[str, dict[str, str]]]:
    folder = root / PROCESSED / "judgmentbench"
    shared = read_rows(folder / "shared_table.csv", ("worker_id", "task_id", "label_value", TIMING_VALUE, TIMING_UNIT,
                                                      "original_record_id", "original_field_names"))
    unique_key(((r["original_record_id"],) for r in shared), folder / "shared_table.csv", "original_record_id")
    linked: dict[str, dict[str, str]] = {}
    for name in ("linked_human_rubric.csv", "linked_human_comparative.csv"):
        for row in read_rows(folder / name, ("original_record_id", "annotation_order")):
            if row["original_record_id"] in linked:
                raise DataCheckError(f"{(folder / name).as_posix()}: original_record_id joins more than one linked record")
            linked[row["original_record_id"]] = {**row, "method": "rubric" if "rubric" in name else "comparative"}
    missing = [r["original_record_id"] for r in shared if r["original_record_id"] not in linked]
    if missing:
        raise DataCheckError(f"{folder.as_posix()}: {len(missing)} shared-table records join no linked record")
    return shared, linked


def _jb_method(row: dict[str, str]) -> str:
    target = json.loads(row["original_field_names"]).get("label_value")
    if target == "rubric_total_points":
        return "rubric"
    if target == "preferred_option":
        return "comparative"
    raise DataCheckError(f"judgmentbench shared_table.csv: original_field_names maps label_value to {target!r}")


def load_judgmentbench(root: Path, group: str = "development") -> RealData:
    shared, linked = _judgmentbench_rows(root)
    development = split_workers(root / PROCESSED / "judgmentbench" / "split-v1" / "worker_split.json", group)
    data = RealData("judgmentbench")
    timing, labels = {}, {}
    by_worker: dict[str, list[dict[str, str]]] = {}
    for row in shared:
        if row["worker_id"] in development:
            if row[TIMING_UNIT] != "s" or linked[row["original_record_id"]]["method"] != _jb_method(row):
                raise DataCheckError(f"judgmentbench shared_table.csv: {TIMING_UNIT} is not s, or the method does not match its linked table")
            by_worker.setdefault(row["worker_id"], []).append(row)
    for worker, items in sorted(by_worker.items()):
        rubric = sorted((r for r in items if _jb_method(r) == "rubric"), key=lambda r: int(linked[r["original_record_id"]]["annotation_order"]))
        orders = [linked[r["original_record_id"]]["annotation_order"] for r in rubric]
        if len(orders) != len(set(orders)):
            raise DataCheckError("judgmentbench linked_human_rubric.csv: annotation_order is not unique within a worker")
        timed = [r for r in items if r[TIMING_VALUE] != ""]
        timing[worker] = _worker([_task(r["original_record_id"], round(float(r[TIMING_VALUE]) * 1000)) for r in timed])
        labels[worker] = _worker([_task(r["original_record_id"], label=r["label_value"]) for r in rubric])
        data.t3_keys[worker] = {r["original_record_id"]: f"{r['task_id']}|{_jb_method(r)}" for r in timed}
    data.views = {"timing": timing, "label": labels}
    return data


def _label_dataset(root: Path, dataset: str, linked_name: str, label_of: object, group: str = "development") -> RealData:
    folder = root / PROCESSED / dataset
    shared = read_rows(folder / "shared_table.csv", ("worker_id", "task_id", "original_record_id"))
    unique_key(((r["worker_id"], r["task_id"]) for r in shared), folder / "shared_table.csv", "(worker_id, task_id)")
    linked_rows = read_rows(folder / linked_name, ("original_record_id",))
    unique_key(((r["original_record_id"],) for r in linked_rows), folder / linked_name, "original_record_id")
    linked = {r["original_record_id"]: r for r in linked_rows}
    development = split_workers(folder / "split-v1" / "worker_split.json", group)
    by_worker: dict[str, list[SimTask]] = {}
    for row in shared:
        if row["worker_id"] in development:
            if row["original_record_id"] not in linked:
                raise DataCheckError(f"{(folder / linked_name).as_posix()}: a shared-table record joins no linked record")
            by_worker.setdefault(row["worker_id"], []).append(_task(row["task_id"], label=label_of(linked[row["original_record_id"]])))  # type: ignore[operator]
    return RealData(dataset, views={"label": {w: _worker(t) for w, t in by_worker.items()}})


GOEMOTIONS_META = ("dataset_id", "original_record_id")


def load_goemotions(root: Path, group: str = "development") -> RealData:
    def emotions(row: dict[str, str]) -> str:
        return ";".join(sorted(k for k, v in row.items() if k not in GOEMOTIONS_META and v == "1"))

    return _label_dataset(root, "goemotions", "linked_emotion_labels.csv", emotions, group)


def load_measuring_hate_speech(root: Path, group: str = "development") -> RealData:
    folder = root / PROCESSED / "measuring_hate_speech"
    read_rows(folder / "linked_ordinal_labels.csv", ("original_record_id", "hatespeech"))
    return _label_dataset(root, "measuring_hate_speech", "linked_ordinal_labels.csv", lambda row: row["hatespeech"], group)


def load_crowdspeech(root: Path, group: str = "development") -> RealData:
    """One transcription is one Logical_Task, keyed by ``original_record_id``: the release holds a few workers
    with two different transcriptions of the same audio, so (worker_id, task_id) is not unique (owner decision)."""
    folder = root / PROCESSED / "crowdspeech"
    shared = read_rows(folder / "shared_table.csv", ("worker_id", "task_id", "human_response", "original_record_id"))
    unique_key(((r["original_record_id"],) for r in shared), folder / "shared_table.csv", "original_record_id")
    development = split_workers(folder / "split-v1" / "worker_split.json", group)
    by_worker: dict[str, list[SimTask]] = {}
    for row in shared:
        if row["worker_id"] in development:
            by_worker.setdefault(row["worker_id"], []).append(_task(row["original_record_id"], reason=" ".join(row["human_response"].split())))
    return RealData("crowdspeech", views={"writing": {w: _worker(t) for w, t in by_worker.items()}})


LOADERS = {
    "dices350": load_dices, "judgmentbench": load_judgmentbench, "goemotions": load_goemotions,
    "measuring_hate_speech": load_measuring_hate_speech, "crowdspeech": load_crowdspeech,
}


# ---------------------------------------------------------------- T3 references


def t3_reference_table(data: RealData) -> dict[str, int]:
    """Median duration per task key over the Development_Group; a key with fewer than 3 durations has none."""
    durations: dict[str, list[int]] = {}
    for worker, view in data.views.get("timing", {}).items():
        for task in view.tasks:
            durations.setdefault(data.t3_keys[worker][task.task_id], []).append(task.duration_ms)
    return {key: round(statistics.median(values)) for key, values in sorted(durations.items()) if len(values) >= T3_MIN_DURATIONS}


def with_t3_references(data: RealData, references: Mapping[str, int]) -> RealData:
    """The timing view with each task's reference attached; a task without a reference does not count for T3."""
    timing = {
        worker: WorkerData(view.tasks, view.events, view.statuses,
                           {t.task_id: references[data.t3_keys[worker][t.task_id]] for t in view.tasks if data.t3_keys[worker][t.task_id] in references})
        for worker, view in data.views.get("timing", {}).items()
    }
    data.views["timing"] = timing
    data.t3_references = dict(references)
    return data


def view_for(definition: str) -> str:
    return {"T": "timing", "L": "label", "W": "writing"}[definition[0]]
