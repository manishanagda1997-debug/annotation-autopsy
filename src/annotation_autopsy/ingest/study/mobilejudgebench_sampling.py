"""Pure MobileJudgeBench task-sample and archive-metadata helpers."""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date

from annotation_autopsy.ingest.study.docs import SamplingPlan, ScopeDecision
from annotation_autopsy.ingest.study.sampling import TaskRecord, TaskSampleResult, draw_task_sample

ELIGIBILITY_RULE = (
    "Eligible tasks are unique trajectory_id values from annotations.csv whose trajectory.json and ui_elements.json "
    "are both listed in CHECKSUMS_files.sha256 and whose benchmark is not android_arena (R23.5)."
)
_SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")


class MobileJudgeBenchSamplingError(ValueError):
    """A MobileJudgeBench sample or archive index is invalid."""


@dataclass(frozen=True)
class SampledArchiveMetadata:
    name: str
    size: int | None
    published_sha256: str
    sampled_trajectory_ids: tuple[str, ...]
    source_url: str
    source_date: str
    size_open_item: str | None


def validate_sampling_records(scope: ScopeDecision, plan: SamplingPlan) -> None:
    """Require the approved rule and seed in both committed records."""
    decision = scope.task_sampling
    task_plan = plan.task_sample
    if decision is None:
        raise MobileJudgeBenchSamplingError("Scope_Decision has no task-sampling decision")
    if decision.eligibility_rule != ELIGIBILITY_RULE or task_plan.eligible_rule.statement != ELIGIBILITY_RULE:
        raise MobileJudgeBenchSamplingError("Scope_Decision and Sampling_Plan do not hold the required eligibility rule")
    if decision.seed != task_plan.seed:
        raise MobileJudgeBenchSamplingError("Scope_Decision and Sampling_Plan seeds differ")
    if task_plan.seed != 20261203 or task_plan.strata_fields != ["task_category", "label_value"]:
        raise MobileJudgeBenchSamplingError("the Sampling_Plan differs from the approved parameters")


def draw_eligible_task_sample(
    records: Sequence[TaskRecord], eligible_ids: Sequence[str], plan: SamplingPlan, scope: ScopeDecision
) -> TaskSampleResult:
    """Draw only from sorted, unique IDs in the verified eligibility document."""
    validate_sampling_records(scope, plan)
    if list(eligible_ids) != sorted(set(eligible_ids)):
        raise MobileJudgeBenchSamplingError("eligibility IDs are not sorted and unique")
    by_id: dict[str, TaskRecord] = {}
    for record in records:
        if record.task_id in by_id:
            raise MobileJudgeBenchSamplingError("the loaded task table contains duplicate task IDs")
        by_id[record.task_id] = record
    missing = [item_id for item_id in eligible_ids if item_id not in by_id]
    incomplete = [
        item_id
        for item_id in eligible_ids
        if item_id in by_id and (not by_id[item_id].required_present or by_id[item_id].stratum is None)
    ]
    if missing:
        raise MobileJudgeBenchSamplingError(f"the Shared_Table is missing {len(missing)} eligible tasks")
    if incomplete:
        raise MobileJudgeBenchSamplingError(f"{len(incomplete)} eligible tasks lack a required field or stratum")
    candidates = [by_id[item_id] for item_id in eligible_ids]
    return draw_task_sample(candidates, plan)


def identify_sampled_archives(
    sampled_ids: Sequence[str],
    manifest_archives: Mapping[str, object],
    source_url: str,
    source_date: str,
) -> tuple[SampledArchiveMetadata, ...]:
    """Match sampled IDs to published manifest entries without opening archive bytes."""
    if not sampled_ids or len(sampled_ids) != len(set(sampled_ids)):
        raise MobileJudgeBenchSamplingError("sampled trajectory IDs are empty or duplicated")
    if not source_url.strip():
        raise MobileJudgeBenchSamplingError("the manifest source URL is empty")
    try:
        parsed_date = date.fromisoformat(source_date)
    except ValueError as exc:
        raise MobileJudgeBenchSamplingError("the manifest source date is not an ISO date") from exc
    if parsed_date.isoformat() != source_date:
        raise MobileJudgeBenchSamplingError("the manifest source date is not an ISO date")

    wanted = set(sampled_ids)
    found: dict[str, tuple[str, Mapping[str, object]]] = {}
    for name, raw_entry in manifest_archives.items():
        if not isinstance(raw_entry, Mapping) or "trajectory_ids" not in raw_entry:
            continue
        if not name or "/" in name or "\\" in name:
            raise MobileJudgeBenchSamplingError("the manifest contains an unsafe archive name")
        trajectory_ids = raw_entry["trajectory_ids"]
        if not isinstance(trajectory_ids, list) or any(type(item) is not str for item in trajectory_ids):
            raise MobileJudgeBenchSamplingError("a manifest trajectory list is invalid")
        matches = sorted(wanted.intersection(trajectory_ids))
        for trajectory_id in matches:
            if trajectory_id in found:
                raise MobileJudgeBenchSamplingError("a sampled trajectory appears in more than one archive")
            found[trajectory_id] = (name, raw_entry)

    missing = wanted - found.keys()
    if missing:
        raise MobileJudgeBenchSamplingError(f"the manifest has no archive entry for {len(missing)} sampled tasks")

    by_name: dict[str, tuple[Mapping[str, object], list[str]]] = {}
    for trajectory_id in sorted(wanted):
        name, entry = found[trajectory_id]
        if name not in by_name:
            by_name[name] = (entry, [])
        by_name[name][1].append(trajectory_id)

    results: list[SampledArchiveMetadata] = []
    for name in sorted(by_name):
        entry, trajectory_ids = by_name[name]
        raw_hash = entry.get("sha256")
        if type(raw_hash) is not str or not _SHA256.fullmatch(raw_hash):
            raise MobileJudgeBenchSamplingError("a sampled archive has no valid published SHA-256")
        raw_size = entry.get("bytes")
        size = raw_size if type(raw_size) is int and raw_size >= 0 else None
        open_item = None if size is not None else "Published metadata does not provide the archive size."
        results.append(
            SampledArchiveMetadata(
                name=name,
                size=size,
                published_sha256=raw_hash.lower(),
                sampled_trajectory_ids=tuple(trajectory_ids),
                source_url=source_url,
                source_date=source_date,
                size_open_item=open_item,
            )
        )
    return tuple(results)
