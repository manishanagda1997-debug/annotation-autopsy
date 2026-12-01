"""Counts, Wilson intervals and the block report (pattern-analysis Requirements 5 and 6; task 5.9).

Every count carries its denominator and a Wilson 95% interval. No overall accuracy, no combined score
and no ranking of workers is produced, and no worker ID appears in any output.

The simulated report needs each worker's block, which only the ground-truth file holds. Before the freeze
this module reads it for the Development_Group only. The Evaluation_Group ground truth is read only by the
join of Requirement 5.4 (``read_evaluation_blocks``): after the Freeze_Record checks pass and after the
predictions are recorded in the Evaluation_Record. The Detectors themselves never read it.
"""

from __future__ import annotations

import csv
import json
import math
from collections.abc import Iterable, Mapping, Sequence
from pathlib import Path

from annotation_autopsy.patterns.detectors import DOES_NOT_FIRE, FIRES, INSUFFICIENT, PREDICTION_FIELDS, UNAVAILABLE, DetectorResult
from annotation_autopsy.patterns.freeze import FreezeError, check_evaluation_step, read_evaluation_record
from annotation_autopsy.simulation.patterns import DEFINITION_IDS

Z95 = 1.959963984540054
PREDICT_STEP = "predict"
EVALUATION_FOLDER = Path("data") / "simulated" / "generated" / "evaluation"
PREDICTIONS = Path("data") / "pattern_analysis" / "predictions_evaluation.csv"
SIMULATED_NOTE = (
    "Simulated results show whether the detectors find constructed patterns. They are not real-world detection "
    "rates, and simulated workers carry no demographic information."
)
REAL_NOTE = "A firing rate is the share of eligible real workers on whom the detector fires. It is not a detection rate or a false-alert rate."


def wilson(successes: int, total: int) -> tuple[float, float] | None:
    """Wilson 95% interval for successes out of total; None when total is 0."""
    if total == 0:
        return None
    p = successes / total
    centre = (p + Z95 * Z95 / (2 * total)) / (1 + Z95 * Z95 / total)
    half = Z95 * math.sqrt(p * (1 - p) / total + Z95 * Z95 / (4 * total * total)) / (1 + Z95 * Z95 / total)
    return (round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4))


def count(successes: int, total: int) -> dict[str, object]:
    interval = wilson(successes, total)
    return {"count": successes, "of": total, "wilson95": list(interval) if interval else None}


# ---------------------------------------------------------------- simulated development


def _blocks(path: Path) -> dict[str, str]:
    with path.open(encoding="utf-8", newline="") as handle:
        return {row["worker_id"]: row["pattern_id"] for row in csv.DictReader(handle)}


def read_blocks(folder: Path) -> dict[str, str]:
    """Worker → block (``pattern_id``) from the Development_Group ground truth, for the report only."""
    if folder.name != "development":
        raise ValueError("before the freeze only the Development_Group ground truth is read")
    return _blocks(folder / "ground_truth.csv")


def read_evaluation_blocks(root: Path) -> dict[str, str]:
    """Worker → block from the Evaluation_Group ground truth, for the join only.

    Refused unless the Freeze_Record checks pass and the predictions are already in the Evaluation_Record.
    """
    check_evaluation_step(root)
    if not any(entry["step"] == PREDICT_STEP for entry in read_evaluation_record(root)):
        raise FreezeError("the predictions are not recorded yet, so the evaluation ground truth stays unread")
    return _blocks(root / EVALUATION_FOLDER / "ground_truth.csv")


def read_predictions(path: Path) -> list[DetectorResult]:
    """The rows of a predictions file, exactly as the predict step wrote them."""
    with path.open(encoding="utf-8", newline="") as handle:
        reader = csv.DictReader(handle)
        if tuple(reader.fieldnames or ()) != PREDICTION_FIELDS:
            raise ValueError(f"{path.name}: the columns are not {list(PREDICTION_FIELDS)}")
        return [DetectorResult(r["worker_id"], r["definition"], r["status"], json.loads(r["values_json"]), r["reason"]) for r in reader]


def block_report(results: Sequence[DetectorResult], blocks: Mapping[str, str], signals: Mapping[str, Sequence[str]]) -> dict[str, object]:
    """Per Detector: its own pattern alone and in each combination, each control apart, each hard case apart."""
    by_block: dict[str, list[str]] = {}
    for worker, block in sorted(blocks.items()):
        by_block.setdefault(block, []).append(worker)
    fired = {(r.worker_id, r.definition) for r in results if r.status == FIRES}
    report: dict[str, object] = {}
    for definition in DEFINITION_IDS:
        rows: dict[str, dict[str, object]] = {"own_pattern": {}, "combinations": {}, "controls": {}, "hard_cases": {}, "other_patterns": {}}
        for block, workers in sorted(by_block.items(), key=lambda kv: _block_order(kv[0])):
            hits = sum(1 for w in workers if (w, definition) in fired)
            entry = {**count(hits, len(workers)), "intended": definition in signals[block]}
            kind = ("own_pattern" if block == definition else "combinations" if block.startswith("K")
                    else "controls" if block.startswith("C") else "hard_cases" if block.startswith("H") else "other_patterns")
            rows[kind][block] = entry
        report[definition] = rows
    return report


def _block_order(block: str) -> tuple[str, int]:
    return (block[0], int(block[1:]))


# ---------------------------------------------------------------- real development


def real_counts(results: Iterable[DetectorResult], cohort_of: Mapping[str, str] | None = None) -> dict[str, object]:
    """Per Definition (and per cohort when given): eligible workers, insufficient, unavailable, and the firing rate."""
    groups: dict[str, dict[str, list[DetectorResult]]] = {}
    for result in results:
        cohort = cohort_of.get(result.worker_id, "unknown") if cohort_of is not None else "all"
        groups.setdefault(cohort, {}).setdefault(result.definition, []).append(result)
    out: dict[str, object] = {}
    for cohort, by_definition in sorted(groups.items()):
        out[cohort] = {
            definition: {
                "eligible_workers": len(eligible := [r for r in rows if r.status in (FIRES, DOES_NOT_FIRE)]),
                "insufficient_data": sum(1 for r in rows if r.status == INSUFFICIENT),
                "unavailable": sum(1 for r in rows if r.status == UNAVAILABLE),
                "firing_rate": count(sum(1 for r in eligible if r.status == FIRES), len(eligible)),
            }
            for definition, rows in sorted(by_definition.items(), key=lambda kv: DEFINITION_IDS.index(kv[0]))
        }
    return out
