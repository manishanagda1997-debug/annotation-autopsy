"""Property 24 (task 8.18): plan versions are retained.
For any first and second plan version, every file of the first (plan, data files, generation records,
hash-only files) is byte-identical after the second is generated and stays at its own version path, and
no non-governed table is in a version folder. Both routes. Synthetic roots only, a fake git and a fixed
clock. No real repository, real data or network.
Validates: Requirements 12.21, 12.22, 20.12, 20.25, 20.26
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import sample_study
import sample_study_workers
import split_study
from annotation_autopsy.ingest.study.docs import SamplingPlan, SplitPlan, write_document
from tests.fixtures import study_synthetic as fx
from tests.study.test_generator_scripts import (
    DS,
    ROUTES,
    SAMPLING,
    SPLIT,
    _now,
    args,
    build_root,
    clean_git,
    folder,
    run_sample,
    run_split,
    run_workers,
    snapshot,
)

SEEDS = st.integers(min_value=0, max_value=10_000)
SETTINGS = settings(max_examples=8, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
SAMPLING2 = "sampling-v2"
SPLIT2 = "split-v2"
# The only artefacts a Plan_Version_Folder or a Version_Folder_Path may hold (R12.21, R20.25).
GOVERNED_NAMES = {
    "sampling_plan.json", "split_plan.json", "sample_generation_record.json", "split_generation_record.json",
    "hash_record.json", "task_sample.json", "final_comparison_sample.json", "worker_sample.json",
    "worker_counts.json", "worker_split.json",
}
NON_GOVERNED = {"shared_table.csv", "load_checks.json", "validation_report.json"}


def _write_second_version(root: Path, task_seed: int, worker_seed: int, split_seed: int) -> None:
    task_plan = {
        "seed": task_seed, "sample_size": 3, "strata_fields": ["task_type"],
        "eligible_rule": {"require_fields": []}, "allocation": "equal", "development_splits": [],
    }
    sampling = fx.sampling_plan(
        dataset_id=DS, plan_version=SAMPLING2, task_sample=task_plan,
        final_comparison_sample={"enabled": False, "final_splits": []},
        worker_sample={"seed": worker_seed, "per_group": {"low": 1, "medium": 1, "high": 1}},
    )
    write_document(folder(root) / "plans" / SAMPLING2 / "sampling_plan.json", SamplingPlan.model_validate(sampling.model_dump(mode="json")))
    split = fx.split_plan(dataset_id=DS, plan_version=SPLIT2, sampling_plan_version=SAMPLING2, seed=split_seed)
    write_document(folder(root) / "plans" / SPLIT2 / "split_plan.json", SplitPlan.model_validate(split.model_dump(mode="json")))


_PLANS = f"data/study_datasets/{DS}/plans"
_PLAN_V2 = f"{_PLANS}/{SAMPLING2}/sampling_plan.json"
_SPLIT_PLAN_V2 = f"{_PLANS}/{SPLIT2}/split_plan.json"


def expected_v2_outputs(route: str) -> set[str]:
    """The files the three v2 generator runs add under the route (R12.21, R20.25), named one by one."""
    plans = {
        "hash_only": (f"{_PLANS}/{SAMPLING2}/hash_record.json", f"{_PLANS}/{SPLIT2}/hash_record.json"),
        "committed": (f"{_PLANS}/{SAMPLING2}/split_generation_record.json", f"{_PLANS}/{SPLIT2}/split_generation_record.json"),
    }[route]
    worker_base = f"data/processed/{DS}" if route == "hash_only" else f"data/samples/{DS}"
    split_base = f"data/processed/{DS}" if route == "hash_only" else f"data/cohorts/{DS}"
    return {
        f"data/samples/{DS}/{SAMPLING2}/task_sample.json",
        f"{_PLANS}/{SAMPLING2}/sample_generation_record.json",
        f"{worker_base}/{SAMPLING2}/worker_sample.json",
        f"{worker_base}/{SAMPLING2}/worker_counts.json",
        plans[0],
        f"{split_base}/{SPLIT2}/worker_split.json",
        plans[1],
    }


def _version_files(root: Path, versions: tuple[str, ...]) -> dict[str, bytes]:
    """Every file whose path has one of the versions as a folder name."""
    return {rel: data for rel, data in snapshot(root).items() if set(rel.split("/")[:-1]) & set(versions)}


def _assert_no_non_governed_table(root: Path, versions: tuple[str, ...]) -> None:
    for rel in _version_files(root, versions):
        name = rel.rsplit("/", 1)[-1]
        assert name in GOVERNED_NAMES, rel
        assert name not in NON_GOVERNED and not name.endswith(".csv"), rel


def _check_retention(root: Path, route: str) -> None:
    assert run_sample(root) == 0
    assert run_workers(root) == 0
    assert run_split(root) == 0
    first = _version_files(root, (SAMPLING, SPLIT))
    # the first version already has its own version folders, and a table of the dataset stays outside them
    assert any(f"/{SAMPLING}/" in rel for rel in first) and any(f"/{SPLIT}/" in rel for rel in first)
    assert any(rel.startswith(f"data/samples/{DS}/{SAMPLING}/") for rel in first)
    if route == "hash_only":
        assert any(rel.startswith(f"data/processed/{DS}/{SAMPLING}/") for rel in first)
        assert any(rel.startswith(f"data/processed/{DS}/{SPLIT}/") for rel in first)
    else:
        assert any(rel.startswith(f"data/cohorts/{DS}/{SPLIT}/") for rel in first)
    _assert_no_non_governed_table(root, (SAMPLING, SPLIT))
    before_all = snapshot(root)

    # generate the second version
    assert sample_study.main(args(root, DS, SAMPLING2), git=clean_git, now=_now) == 0
    assert sample_study_workers.main(args(root, DS, SAMPLING2), git=clean_git, now=_now) == 0
    assert split_study.main(args(root, DS, SPLIT2), git=clean_git, now=_now) == 0

    after_all = snapshot(root)
    # every file of the first version is byte-identical and at its own path
    assert {rel: after_all.get(rel) for rel in first} == first
    # the two v2 plan files were written before the first run and are inputs, not outputs
    plan_inputs = {_PLAN_V2, _SPLIT_PLAN_V2}
    assert plan_inputs <= set(before_all)
    assert {rel: before_all[rel] for rel in plan_inputs} == {rel: after_all[rel] for rel in plan_inputs}
    # nothing that existed before the v2 runs changed
    assert {rel: data for rel, data in after_all.items() if rel in before_all} == before_all
    # the v2 runs added exactly the named output files of the route, no more and no fewer
    assert set(after_all) - set(before_all) == expected_v2_outputs(route)
    # every v2 file is a governed artefact in a v2 folder
    second = _version_files(root, (SAMPLING2, SPLIT2))
    assert set(second) == expected_v2_outputs(route) | plan_inputs
    assert not set(second) & set(first)
    _assert_no_non_governed_table(root, (SAMPLING, SPLIT, SAMPLING2, SPLIT2))
    # the dataset's own tables stay where they were
    for name in NON_GOVERNED:
        assert (root / "data" / "processed" / DS / name).read_bytes() == before_all[f"data/processed/{DS}/{name}"]


@pytest.mark.parametrize("route", ROUTES)
@SETTINGS
@given(task_seed=SEEDS, worker_seed=SEEDS, split_seed=SEEDS)
def test_first_version_is_retained_after_a_second_version(route: str, task_seed: int, worker_seed: int, split_seed: int) -> None:
    with tempfile.TemporaryDirectory(prefix="aa-retain-") as raw:
        root = Path(raw)
        build_root(root, route=route)
        _write_second_version(root, task_seed, worker_seed, split_seed)
        _check_retention(root, route)


@pytest.mark.parametrize("route", ROUTES)
def test_second_version_does_not_refuse_because_of_the_first(tmp_path: Path, route: str) -> None:
    build_root(tmp_path, route=route)
    _write_second_version(tmp_path, 3, 4, 5)
    _check_retention(tmp_path, route)
    # a same-version rerun is still refused and changes nothing
    before = snapshot(tmp_path)
    assert run_sample(tmp_path) == 3
    assert snapshot(tmp_path) == before
