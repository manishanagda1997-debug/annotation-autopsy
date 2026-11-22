"""Property 22 (task 8.15): the generators are independent and never overwrite.

For any plan seeds, either execution order of the task-sample and worker-file generators and both routes,
both generators succeed, a normal rerun of one is refused naming only its own existing paths, and neither
generator changes, replaces or refuses on the other's files (compared byte for byte). The group-level
fixture (``privacyalign`` shape) has no worker files, so only the task-sample generator writes there.

Synthetic roots only, a fake git and a fixed clock. No real repository, real data or network.

Validates: Requirements 11.13, 12.25, 12.28, 20.24
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.docs import SamplingPlan, write_document
from tests.fixtures import study_synthetic as fx
from tests.study.test_generator_scripts import (
    DS,
    GROUP_DS,
    ROUTES,
    SAMPLING,
    STATEMENT,
    build_root,
    folder,
    run_sample,
    run_split,
    run_workers,
    snapshot,
    version_paths,
)

ORDERS = (("sample", "workers"), ("workers", "sample"))
SEEDS = st.integers(min_value=0, max_value=10_000)
SETTINGS = settings(max_examples=12, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])

RUNNERS = {"sample": run_sample, "workers": run_workers}
OWNED = {"sample": ("task_sample", "sample_record"), "workers": ("worker_sample", "worker_counts", "worker_record")}


def _rewrite_seeds(root: Path, task_seed: int, worker_seed: int) -> None:
    """Replace the committed Sampling_Plan with one that differs only in its two seeds."""
    task_plan = {
        "seed": task_seed, "sample_size": 4, "strata_fields": ["task_type"],
        "eligible_rule": {"require_fields": []}, "allocation": "equal", "development_splits": [],
    }
    plan = fx.sampling_plan(
        dataset_id=DS, plan_version=SAMPLING, task_sample=task_plan,
        final_comparison_sample={"enabled": False, "final_splits": []},
        worker_sample={"seed": worker_seed, "per_group": {"low": 1, "medium": 1, "high": 1}},
    )
    write_document(folder(root) / "plans" / SAMPLING / "sampling_plan.json", SamplingPlan.model_validate(plan.model_dump(mode="json")))


def _rel(root: Path, path: Path) -> str:
    return path.relative_to(root).as_posix()


def _check_independence(root: Path, order: tuple[str, str], route: str, err_of: Any) -> None:
    paths = version_paths(root, route)
    own_bytes: dict[str, dict[str, bytes]] = {}
    for position, name in enumerate(order):
        before = snapshot(root)
        assert RUNNERS[name](root) == 0
        after = snapshot(root)
        # the second generator adds only its own files and changes nothing that was already there
        assert {k: v for k, v in after.items() if k in before} == before
        assert set(after) - set(before) == {_rel(root, paths[k]) for k in OWNED[name]}
        own_bytes[name] = {k: paths[k].read_bytes() for k in OWNED[name]}
        if position == 1:
            first = order[0]
            assert {k: paths[k].read_bytes() for k in OWNED[first]} == own_bytes[first]
    for name, other in (("sample", "workers"), ("workers", "sample")):
        before = snapshot(root)
        assert RUNNERS[name](root) == 3  # a normal rerun is refused
        err = err_of()
        assert all(_rel(root, paths[k]) in err for k in OWNED[name])
        assert not any(_rel(root, paths[k]) in err for k in OWNED[other])
        assert snapshot(root) == before


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("order", ORDERS)
@SETTINGS
@given(task_seed=SEEDS, worker_seed=SEEDS)
def test_generators_independent_for_any_seeds_order_and_route(
    order: tuple[str, str], route: str, task_seed: int, worker_seed: int, capsys: pytest.CaptureFixture[str]
) -> None:
    with tempfile.TemporaryDirectory(prefix="aa-indep-") as raw:
        root = Path(raw)
        build_root(root, route=route)
        _rewrite_seeds(root, task_seed, worker_seed)
        capsys.readouterr()
        _check_independence(root, order, route, lambda: capsys.readouterr().err)


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("order", ORDERS)
def test_a_present_file_of_one_generator_does_not_block_the_other(tmp_path: Path, order: tuple[str, str], route: str) -> None:
    build_root(tmp_path, route=route)
    paths = version_paths(tmp_path, route)
    first, second = order
    assert RUNNERS[first](tmp_path) == 0
    # the splitter's files exist too: they block neither generator
    if first == "workers":
        assert run_split(tmp_path) == 0
    split_bytes = {k: paths[k].read_bytes() for k in ("split", "split_record") if paths[k].exists()}
    assert RUNNERS[second](tmp_path) == 0
    assert {k: paths[k].read_bytes() for k in split_bytes} == split_bytes


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("order", ORDERS)
def test_group_level_dataset_only_the_task_sample_generator_writes(
    tmp_path: Path, order: tuple[str, str], route: str, capsys: pytest.CaptureFixture[str]
) -> None:
    build_root(tmp_path, ds=GROUP_DS, group_level=True, route=route)
    base = tmp_path / "data" / "samples" / GROUP_DS / SAMPLING
    record = folder(tmp_path, GROUP_DS) / "plans" / SAMPLING / "sample_generation_record.json"
    owned = [base / "task_sample.json", base / "final_comparison_sample.json", record]
    for name in order:
        before = snapshot(tmp_path)
        code = RUNNERS[name](tmp_path, ds=GROUP_DS)
        out = capsys.readouterr()
        assert code == 0
        if name == "workers":
            assert STATEMENT in out.out and snapshot(tmp_path) == before
        else:
            assert {k: v for k, v in snapshot(tmp_path).items() if k in before} == before
    written = {p: p.read_bytes() for p in owned}
    assert run_sample(tmp_path, ds=GROUP_DS) == 3
    err = capsys.readouterr().err
    assert all(_rel(tmp_path, p) in err for p in owned)
    assert {p: p.read_bytes() for p in owned} == written
