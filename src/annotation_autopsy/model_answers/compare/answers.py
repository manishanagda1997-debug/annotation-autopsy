"""The stored model answers of one dataset run, one final answer per Case, in original identities. For a pair Task_Type the
preference as presented to the model is also kept, for the position share only."""
from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Final

from annotation_autopsy.model_answers.records import read_records, records_path

SUMMARIES_DIR: Final[str] = "data/model_answers/summaries"
MANIFEST: Final[str] = "data/model_answers/manifests/{dataset}/{task}/m1.json"
# The error classes of a limit stop (R10.15). Written as text, so this module needs no provider import.
LIMIT_STOP_CLASSES: Final[frozenset[str]] = frozenset({"quota", "unclassified_429", "rate_limit_paused"})


@dataclass(frozen=True)
class RunAnswers:
    run_id: str
    provider: str
    model_id: str
    dataset_id: str
    task_type: str
    template_version: str
    valid: dict[str, dict[str, Any]]
    outcome_counts: dict[str, int]
    status_counts: dict[str, int]
    presented_preference: dict[str, str] = field(default_factory=dict)


class StoredRunMissing(Exception):
    """A run has no stored summary yet. The comparison never reads human evidence before the run is stored."""


class RunIntegrityError(Exception):
    """The records of a run do not form one run of one dataset, Task_Type, model and template version."""


def load_run(root: Path, run_id: str, dataset_id: str, task_type: str, case_keys: list[str]) -> RunAnswers:
    """Check that the run is stored and whole, then let the final attempt of every Case decide it.

    Every record must name ``run_id``, ``dataset_id`` and ``task_type``, one provider, one model and one template
    version, and a Case of the manifest. Valid answers are kept; every other outcome is only counted. A Case whose final
    attempt is a limit stop is counted as ``stopped_by_provider_limit``, apart from a model failure. A manifest Case with no record
    stays missing.
    """
    if not (root / SUMMARIES_DIR / f"{run_id}.json").is_file():
        raise StoredRunMissing(f"run {run_id} has no stored summary")
    records = read_records(records_path(root, run_id))
    if not records:
        raise StoredRunMissing(f"run {run_id} has no run records")
    wanted = frozenset(case_keys)
    for name, expected in (("run_id", run_id), ("dataset_id", dataset_id), ("task_type", task_type)):
        if {r[name] for r in records} != {expected}:
            raise RunIntegrityError(f"run {run_id}: a record has another {name}")
    for name in ("provider", "requested_model_id", "template_version"):
        if len({r[name] for r in records}) != 1:
            raise RunIntegrityError(f"run {run_id}: the records have more than one {name}")
    outside = sorted({r["case_key"] for r in records} - wanted)
    if outside:
        raise RunIntegrityError(f"run {run_id}: {len(outside)} recorded Case(s) are not in the manifest")
    last: dict[str, dict[str, Any]] = {}
    for record in sorted(records, key=lambda r: r["attempt"]):
        last[record["case_key"]] = record
    valid = {
        k: {f: v for f, v in r["answer_original"].items() if f != "rationale"}
        for k, r in last.items()
        if r["validation_outcome"] == "valid" and r["answer_original"] is not None
    }
    presented = {
        k: last[k]["answer_presented"]["preference"]
        for k in valid
        if isinstance(last[k].get("answer_presented"), dict) and "preference" in last[k]["answer_presented"]
    }
    first = records[0]
    return RunAnswers(
        run_id=run_id,
        provider=first["provider"],
        model_id=first["requested_model_id"],
        dataset_id=dataset_id,
        task_type=task_type,
        template_version=first["template_version"],
        valid=valid,
        outcome_counts={
            "valid_answer": len(valid),
            "schema_invalid_answer": sum(1 for r in last.values() if r["validation_outcome"] == "invalid"),
            "refusal": sum(1 for r in last.values() if r["validation_outcome"] == "refused"),
            "no_answer_received": sum(
                1 for r in last.values() if r["validation_outcome"] not in ("valid", "invalid", "refused") and r["error_class"] not in LIMIT_STOP_CLASSES
            ),
            "stopped_by_provider_limit": sum(
                1 for r in last.values() if r["validation_outcome"] not in ("valid", "invalid", "refused") and r["error_class"] in LIMIT_STOP_CLASSES
            ),
            "no_recorded_attempt": sum(1 for k in case_keys if k not in last),
        },
        status_counts=dict(sorted(Counter(r["status"] for r in last.values()).items())),
        presented_preference=presented,
    )


def matched_cases(*runs: RunAnswers) -> frozenset[str]:
    """The Cases with a valid answer in every given run. A model-to-model comparison uses only these, so a difference
    in which Cases each model answered is never read as a difference in model behaviour."""
    if not runs:
        return frozenset()
    shared = set(runs[0].valid)
    for run in runs[1:]:
        shared &= set(run.valid)
    return frozenset(shared)


def load_manifest(root: Path, dataset_id: str, task_type: str) -> tuple[dict[str, Any], str]:
    """The committed Case_Manifest and the SHA-256 of its bytes, read without the request modules."""
    data = (root / MANIFEST.format(dataset=dataset_id, task=task_type)).read_bytes()
    manifest = json.loads(data.decode("utf-8"))
    if manifest.get("dataset_id") != dataset_id or manifest.get("task_type") != task_type:
        raise ValueError("the manifest is for another dataset or Task_Type")
    return manifest, hashlib.sha256(data).hexdigest()
