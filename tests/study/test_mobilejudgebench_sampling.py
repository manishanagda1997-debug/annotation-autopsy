"""MobileJudgeBench Sampling_Plan and R23.7 scope-decision checks."""

from __future__ import annotations

import json
from pathlib import Path
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from annotation_autopsy.ingest.study.docs import (
    DatasetRecord,
    PinFile,
    SampledScreenshotArchive,
    SamplingPlan,
    ScopeDecision,
    dumps_document,
    read_document,
)
from annotation_autopsy.ingest.study.mobilejudgebench_sampling import (
    MobileJudgeBenchSamplingError,
    draw_eligible_task_sample,
    identify_sampled_archives,
)
from annotation_autopsy.ingest.study.sampling import Table, TaskRecord
from record_mobilejudgebench_archive_sample import build_sampled_archive_records

ROOT = Path(__file__).resolve().parents[2]
DATASET_ID = "mobilejudgebench"
SCOPE_PATH = ROOT / "data" / "study_datasets" / DATASET_ID / "scope_decision.json"
PLAN_PATH = ROOT / "data" / "study_datasets" / DATASET_ID / "plans" / "sampling-v1" / "sampling_plan.json"
ELIGIBILITY_RULE = (
    "Eligible tasks are unique trajectory_id values from annotations.csv whose trajectory.json and ui_elements.json "
    "are both listed in CHECKSUMS_files.sha256 and whose benchmark is not android_arena (R23.5)."
)
SEED = 20261203


def test_scope_and_plan_record_the_same_r237_rule_and_seed() -> None:
    scope = read_document(SCOPE_PATH, ScopeDecision)
    plan = read_document(PLAN_PATH, SamplingPlan)

    assert scope.task_sampling is not None
    assert scope.task_sampling.eligibility_rule == ELIGIBILITY_RULE
    assert scope.task_sampling.seed == SEED
    assert plan.task_sample.eligible_rule.statement == ELIGIBILITY_RULE
    assert plan.task_sample.seed == SEED
    assert scope.task_sampling.eligibility_rule == plan.task_sample.eligible_rule.statement
    assert scope.task_sampling.seed == plan.task_sample.seed


def test_mobilejudgebench_scope_and_plan_round_trip_canonically() -> None:
    scope = read_document(SCOPE_PATH, ScopeDecision)
    plan = read_document(PLAN_PATH, SamplingPlan)

    assert dumps_document(scope).encode("utf-8") == SCOPE_PATH.read_bytes()
    assert dumps_document(plan).encode("utf-8") == PLAN_PATH.read_bytes()


def test_new_sampling_fields_reject_unknown_fields() -> None:
    scope = read_document(SCOPE_PATH, ScopeDecision)
    scope_data = scope.model_dump(mode="json")
    scope_data["task_sampling"]["unexpected"] = "synthetic"
    with pytest.raises(ValidationError):
        ScopeDecision.model_validate(scope_data)

    plan = read_document(PLAN_PATH, SamplingPlan)
    plan_data = plan.model_dump(mode="json")
    plan_data["task_sample"]["eligible_rule"]["unexpected"] = "synthetic"
    with pytest.raises(ValidationError):
        SamplingPlan.model_validate(plan_data)


def test_legacy_scope_and_sampling_plan_documents_omit_the_optional_fields() -> None:
    scope_paths = (ROOT / "data" / "study_datasets").glob("*/scope_decision.json")
    for path in scope_paths:
        if path.parent.name == DATASET_ID:
            continue
        scope = read_document(path, ScopeDecision)
        assert scope.task_sampling is None
        assert "task_sampling" not in dumps_document(scope)

    plan_paths = (ROOT / "data" / "study_datasets").glob("*/plans/*/sampling_plan.json")
    for path in plan_paths:
        if path.parts[-4] == DATASET_ID:
            continue
        plan = read_document(path, SamplingPlan)
        assert plan.task_sample.eligible_rule.statement is None
        assert '"statement"' not in dumps_document(plan)


def test_task_sample_uses_only_the_eligible_ids_from_the_supplied_document() -> None:
    scope = read_document(SCOPE_PATH, ScopeDecision)
    plan = read_document(PLAN_PATH, SamplingPlan)
    eligible = ["synthetic/a/task-1", "synthetic/b/task-2"]
    records = [
        TaskRecord(eligible[0], "single_app|1", None, False, True),
        TaskRecord(eligible[1], "cross_app|0", None, False, True),
        TaskRecord("synthetic/c/not-eligible", "single_app|1", None, False, True),
    ]

    result = draw_eligible_task_sample(records, eligible, plan, scope)

    assert {item.task_id for item in result.selected} <= set(eligible)
    assert len(result.selected) == 2


def test_task_sample_refuses_missing_duplicate_or_incomplete_eligible_rows() -> None:
    scope = read_document(SCOPE_PATH, ScopeDecision)
    plan = read_document(PLAN_PATH, SamplingPlan)
    eligible = ["synthetic/a/task-1"]
    complete = TaskRecord(eligible[0], "single_app|1", None, False, True)

    with pytest.raises(MobileJudgeBenchSamplingError, match="missing 1"):
        draw_eligible_task_sample([], eligible, plan, scope)
    with pytest.raises(MobileJudgeBenchSamplingError, match="duplicate task IDs"):
        draw_eligible_task_sample([complete, complete], eligible, plan, scope)
    with pytest.raises(MobileJudgeBenchSamplingError, match="lack a required field"):
        draw_eligible_task_sample([TaskRecord(eligible[0], None, None, False, False)], eligible, plan, scope)


def test_archive_identification_uses_only_published_manifest_fields() -> None:
    ids = ["synthetic/a/task-1", "synthetic/b/task-2"]
    manifest = {
        "synthetic-one.tar": {"bytes": 10, "sha256": "a" * 64, "trajectory_ids": [ids[0]]},
        "synthetic-two.tar": {"bytes": 20, "sha256": "b" * 64, "trajectory_ids": [ids[1]]},
        "synthetic-metadata.tar.gz": {"bytes": 5, "sha256": "c" * 64},
    }

    archives = identify_sampled_archives(ids, manifest, "https://example.invalid/manifest.json", "2026-12-03")

    assert [(item.name, item.size, item.sampled_trajectory_ids) for item in archives] == [
        ("synthetic-one.tar", 10, (ids[0],)),
        ("synthetic-two.tar", 20, (ids[1],)),
    ]
    assert all(item.source_url.endswith("manifest.json") and item.source_date == "2026-12-03" for item in archives)
    assert all(item.size_open_item is None for item in archives)


def test_archive_without_a_published_size_is_open_item_and_never_downloaded() -> None:
    item_id = "synthetic/a/task-1"
    manifest = {"synthetic-one.tar": {"sha256": "a" * 64, "trajectory_ids": [item_id]}}

    archive = identify_sampled_archives([item_id], manifest, "https://example.invalid/manifest.json", "2026-12-03")[0]

    assert archive.size is None
    assert archive.size_open_item == "Published metadata does not provide the archive size."


def test_sampled_archive_record_is_strict_and_round_trips() -> None:
    record_path = ROOT / "data" / "study_datasets" / DATASET_ID / "dataset_record.json"
    record = read_document(record_path, DatasetRecord)
    archive = SampledScreenshotArchive(
        name="synthetic.tar",
        size=10,
        published_sha256="a" * 64,
        sampled_trajectory_ids=["synthetic/a/task-1"],
        source_url="https://example.invalid/manifest.json",
        source_date="2026-12-03",
    )
    updated = record.model_copy(update={"sampled_screenshot_archives": [archive]})
    rendered = dumps_document(updated)
    assert "sampled_screenshot_archives" not in dumps_document(record)
    restored = DatasetRecord.model_validate(json.loads(rendered))

    assert dumps_document(restored) == rendered
    payload = restored.model_dump(mode="json")
    payload["sampled_screenshot_archives"][0]["unexpected"] = "synthetic"
    with pytest.raises(ValidationError):
        DatasetRecord.model_validate(payload)
    with pytest.raises(ValidationError, match="size_open_item"):
        SampledScreenshotArchive(
            name="synthetic.tar",
            size=None,
            published_sha256="a" * 64,
            sampled_trajectory_ids=["synthetic/a/task-1"],
            source_url="https://example.invalid/manifest.json",
            source_date="2026-12-03",
        )


def test_archive_record_builder_carries_the_size_open_item() -> None:
    item_id = "synthetic/a/task-1"
    records = build_sampled_archive_records(
        [item_id],
        {"synthetic.tar": {"sha256": "a" * 64, "trajectory_ids": [item_id]}},
        "https://example.invalid/manifest.json",
        "2026-12-03",
    )

    assert len(records) == 1
    assert records[0].name == "synthetic.tar"
    assert records[0].size is None
    assert records[0].size_open_item is not None
    assert records[0].sampled_trajectory_ids == [item_id]


def test_generator_branch_reads_only_the_eligible_ids_from_synthetic_tables(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from annotation_autopsy.ingest.study import generation
    from annotation_autopsy.ingest.study.paths import StudyPaths

    record = read_document(ROOT / "data" / "study_datasets" / DATASET_ID / "dataset_record.json", DatasetRecord)
    scope = read_document(SCOPE_PATH, ScopeDecision)
    plan = read_document(PLAN_PATH, SamplingPlan)
    pin = read_document(ROOT / "data" / "study_datasets" / DATASET_ID / "pin_file.json", PinFile)
    eligible_ids = ["synthetic/a/task-1", "synthetic/b/task-2"]
    shared = Table(
        ("task_id", "task_category", "label_value"),
        (
            (eligible_ids[0], "single_app", "1"),
            (eligible_ids[1], "cross_app", "0"),
            ("synthetic/c/not-eligible", "single_app", "1"),
        ),
    )
    processed = tmp_path / "data" / "processed" / DATASET_ID
    processed.mkdir(parents=True)
    (processed / "load_checks.json").write_text("{}\n", encoding="utf-8", newline="\n")
    written: dict[str, bytes] = {}

    monkeypatch.setattr(generation, "_dataset_record", lambda *_args: record)
    monkeypatch.setattr(generation, "_load_plan", lambda *_args: (plan, "a" * 64, "synthetic-plan.json"))
    monkeypatch.setattr(generation, "_field_mapping", lambda *_args: object())
    monkeypatch.setattr(generation, "validate_plan_against_mapping", lambda *_args: None)
    monkeypatch.setattr(generation, "_require_verified_load", lambda *_args: None)
    monkeypatch.setattr(generation, "_read_tables", lambda *_args: (shared, {}))
    monkeypatch.setattr(
        generation,
        "read_document",
        lambda path, _kind: scope if path.name == "scope_decision.json" else pin,
    )
    monkeypatch.setattr(
        generation,
        "read_eligibility",
        lambda _path: SimpleNamespace(eligible_ids=eligible_ids, revision=pin.revision),
    )
    monkeypatch.setattr(generation, "check_pin_file", lambda *_args: [])
    monkeypatch.setattr(generation, "verify_eligibility_sources", lambda *_args: None)

    def capture_generation(_layout, _spec, _git, _now, compute):
        written.update(compute())
        return generation.GenerationResult((), tmp_path / "record.json", "b" * 40, "2026-12-03T00:00:00Z")

    monkeypatch.setattr(generation, "run_generation", capture_generation)
    outcome = generation.generate_task_sample(
        StudyPaths(tmp_path), DATASET_ID, "sampling-v1", lambda _args: "b" * 40,
        lambda: datetime(2026, 12, 3, tzinfo=timezone.utc),
    )

    payload = json.loads(written["task_sample.json"])
    selected_ids = {item["task_id"] for item in payload["tasks"]}
    assert selected_ids == set(eligible_ids)
    assert "synthetic/c/not-eligible" not in selected_ids
    assert outcome.notes[0] == "selected 2 tasks"
