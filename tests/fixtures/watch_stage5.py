"""Synthetic Stage 5 inputs for the Stage 6 tests (task 3).

Every value is invented. Worker IDs start with ``synworker`` and never equal a real or simulated Stage 5 ID. The
fixture writes a small repository tree with a freeze record, an evaluation record chain built by the Stage 5 chain
rule, a rules file, an applicability file, real-dataset aggregate results and a prediction file.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from pathlib import Path

PATTERNS = ("A1", "A2", "A3", "A4", "L1", "L2", "L3", "T1", "T2", "T3", "T4", "T5", "W1", "W2")
VALUES = {"A1": {"tasks": 40, "tasks_with_signals": 12}, "L2": {"agreement": 0.31, "distinct_labels": 2, "records": 40,
          "top_label_share": 0.9, "frame": "never copied"}, "T1": {"distinct_durations": 3, "records": 40}}


AGGREGATE = {"dataset_id": "dices350", "note": "synthetic", "rules_version": "rules-v1", "evaluation": {"counts": {
    "retained_10": {"L1": {"eligible_workers": 10, "firing_rate": {"count": 1, "of": 10, "wilson95": [0.018, 0.404]},
                           "insufficient_data": 0, "unavailable": 0, "group_breakdown": {"never": "copied"}}}}}}


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write(root: Path, name: str, data: bytes) -> str:
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return _sha(data)


def prediction_bytes(workers: int = 3) -> bytes:
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["worker_id", "definition", "status", "values_json", "reason"])
    for w in range(workers):
        for code in PATTERNS:
            fires = (w, code) in {(0, "A1"), (0, "L2"), (1, "T1")}
            values = VALUES.get(code, {"records": 40})
            writer.writerow([f"synworker{w:03d}", code, "fires" if fires else "does_not_fire", json.dumps(values),
                             "synthetic free-form reason that is never copied"])
    return out.getvalue().encode("utf-8")


def write_stage5(root: Path, *, predictions: bytes | None = None) -> Path:
    """Write the synthetic Stage 5 tree under ``root`` and return ``root``."""
    rules = {code: {"description": f"synthetic rule {code}"} for code in PATTERNS}
    rules.update({"min_logical_tasks": 20, "rules_version": "rules-v1"})
    items = {
        "data/pattern_analysis/rules_v1.json": _write(root, "data/pattern_analysis/rules_v1.json", json.dumps(rules).encode()),
        "results/pattern_analysis/applicability.json": _write(
            root, "results/pattern_analysis/applicability.json",
            json.dumps({"dices350": {c: {"status": "applicable" if c == "L1" else "not applicable", "reason": "synthetic"} for c in PATTERNS}, "privacyalign": {c: {"status": "not applicable", "reason": "synthetic"} for c in PATTERNS}}).encode()),
        "results/pattern_analysis/real_dices350.json": _write(
            root, "results/pattern_analysis/real_dices350.json", json.dumps({"dataset_id": "dices350", "workers": 10}).encode()),
        "results/pattern_analysis/real_privacyalign.json": _write(
            root, "results/pattern_analysis/real_privacyalign.json", json.dumps({"dataset_id": "privacyalign"}).encode()),
    }
    freeze = json.dumps({"hash": "sha256", "items": items, "record_version": "freeze-v1"}, sort_keys=True).encode()
    _write(root, "data/pattern_analysis/freeze_record.json", freeze)
    pred_sha = _write(root, "data/pattern_analysis/predictions_evaluation.csv", predictions or prediction_bytes())
    eval_sha = _write(root, "results/pattern_analysis/real_dices350_evaluation.json",
                      json.dumps(AGGREGATE).encode())
    steps = [("predict", {"data/pattern_analysis/predictions_evaluation.csv": pred_sha}),
             ("real_dices350", {"results/pattern_analysis/real_dices350_evaluation.json": eval_sha})]
    digest, lines = hashlib.sha256(freeze), []
    for step, outputs in steps:
        line = json.dumps({"outputs": outputs, "previous": digest.hexdigest(), "step": step}, sort_keys=True) + "\n"
        lines.append(line)
        digest.update(line.encode("utf-8"))
    _write(root, "data/pattern_analysis/evaluation_record.jsonl", "".join(lines).encode("utf-8"))
    return root


def review_for(root: Path) -> dict:
    """A disclosure review that matches the synthetic files under ``root``."""
    names = ["results/pattern_analysis/applicability.json", "results/pattern_analysis/real_dices350_evaluation.json",
             "results/pattern_analysis/real_privacyalign.json"]
    return {"aggregation_level": "cohort_counts_per_pattern", "reporting_frequency": "once_per_frozen_stage5_evaluation",
            "files": {n: _sha((root / n).read_bytes()) for n in names}}
