"""Task 8.19 (R12.13): the Worker_Sample and the Dataset_Worker_Split_File are generated independently.
Runtime spy: with every open call recorded, the worker-sample generator never opens a Dataset_Worker_Split_File
and the splitter never opens a Worker_Sample (it may open only the Worker_Count_File and its record).
Static scan: the split file name and the ``worker_split`` attribute never appear in the worker-sample modules,
and the worker-sample file name and the ``worker_sample`` attribute never appear in the splitter modules.
Names are matched as text, so a path built at run time is covered only by the spy.
``generation.py`` is the shared orchestration module of both generators and is not scanned.
Synthetic roots only, a fake git and a fixed clock. No real repository, real data or network.
"""
from __future__ import annotations

import builtins
import io
import os
import pathlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import pytest
import sample_study_workers
import split_study

from annotation_autopsy.ingest.study.docs import SamplingPlan, SplitPlan, write_document
from tests.fixtures import study_synthetic as fx
from tests.study.test_generator_scripts import DS, ROUTES, SAMPLING, SPLIT, _now, args, build_root, clean_git, folder

REPO_ROOT = Path(__file__).resolve().parents[2]
STUDY_SRC = REPO_ROOT / "src" / "annotation_autopsy" / "ingest" / "study"
SAMPLING2 = "sampling-v2"
SPLIT2 = "split-v2"
SPLIT_FILE = "worker_split.json"
SAMPLE_FILE = "worker_sample.json"
COUNTS_FILE = "worker_counts.json"

# The modules of each generator (task 8.19). generation.py serves both and is not scanned.
WORKER_SAMPLE_MODULES = [REPO_ROOT / "scripts" / "sample_study_workers.py", STUDY_SRC / "sampling.py"]
SPLITTER_MODULES = [
    REPO_ROOT / "scripts" / "split_study.py",
    STUDY_SRC / "splitting.py",
    STUDY_SRC / "splitting_input.py",
]


# ---------------------------------------------------------------- runtime spy


@contextmanager
def spy_opens() -> Iterator[list[str]]:
    """Record the path of every file opened through ``open``, ``io.open``, ``Path.open`` and ``os.open``."""
    seen: list[str] = []

    def record(target: Any) -> None:
        if isinstance(target, (str, bytes, os.PathLike)):
            seen.append(os.fsdecode(target).replace("\\", "/"))

    real_builtin, real_io, real_path, real_os = builtins.open, io.open, pathlib.Path.open, os.open

    def wrap(real: Callable[..., Any]) -> Callable[..., Any]:
        def spy(file: Any, *a: Any, **k: Any) -> Any:
            record(file)
            return real(file, *a, **k)

        return spy

    def path_open(self: Path, *a: Any, **k: Any) -> Any:
        record(self)
        return real_path(self, *a, **k)

    builtins.open, io.open, pathlib.Path.open, os.open = wrap(real_builtin), wrap(real_io), path_open, wrap(real_os)  # type: ignore[assignment]
    try:
        yield seen
    finally:
        builtins.open, io.open, pathlib.Path.open, os.open = real_builtin, real_io, real_path, real_os  # type: ignore[assignment]


def _names(opened: list[str]) -> set[str]:
    return {p.rsplit("/", 1)[-1] for p in opened}


def _write_second_plans(root: Path) -> None:
    task_plan = {
        "seed": 3, "sample_size": 3, "strata_fields": ["task_type"], "eligible_rule": {"require_fields": []},
        "allocation": "equal", "development_splits": [],
    }
    sampling = fx.sampling_plan(
        dataset_id=DS, plan_version=SAMPLING2, task_sample=task_plan,
        final_comparison_sample={"enabled": False, "final_splits": []},
        worker_sample={"seed": 4, "per_group": {"low": 1, "medium": 1, "high": 1}},
    )
    write_document(folder(root) / "plans" / SAMPLING2 / "sampling_plan.json", SamplingPlan.model_validate(sampling.model_dump(mode="json")))
    split = fx.split_plan(dataset_id=DS, plan_version=SPLIT2, sampling_plan_version=SAMPLING2, seed=5)
    write_document(folder(root) / "plans" / SPLIT2 / "split_plan.json", SplitPlan.model_validate(split.model_dump(mode="json")))


def _workers(root: Path, version: str) -> int:
    return sample_study_workers.main(args(root, DS, version), git=clean_git, now=_now)


def _split(root: Path, version: str) -> int:
    return split_study.main(args(root, DS, version), git=clean_git, now=_now)


@pytest.mark.parametrize("route", ROUTES)
def test_worker_sample_generator_never_opens_a_split_file(tmp_path: Path, route: str) -> None:
    build_root(tmp_path, route=route)
    _write_second_plans(tmp_path)
    assert _workers(tmp_path, SAMPLING) == 0
    assert _split(tmp_path, SPLIT) == 0  # a split file now exists on disk
    assert any(p.name == SPLIT_FILE for p in tmp_path.rglob("*") if p.is_file())
    with spy_opens() as opened:
        assert _workers(tmp_path, SAMPLING2) == 0
    assert opened, "the spy recorded no open call, so it proves nothing"
    assert SPLIT_FILE not in _names(opened)
    assert not [p for p in opened if f"/{SPLIT}/" in p or f"/{SPLIT2}/" in p or "/cohorts/" in p]


@pytest.mark.parametrize("route", ROUTES)
def test_splitter_never_opens_a_worker_sample(tmp_path: Path, route: str) -> None:
    build_root(tmp_path, route=route)
    _write_second_plans(tmp_path)
    assert _workers(tmp_path, SAMPLING) == 0
    assert _workers(tmp_path, SAMPLING2) == 0  # Worker_Samples exist on disk for both versions
    with spy_opens() as opened:
        assert _split(tmp_path, SPLIT2) == 0
    assert opened, "the spy recorded no open call, so it proves nothing"
    names = _names(opened)
    assert SAMPLE_FILE not in names
    # the splitter's one read of the worker files is the Worker_Count_File of its own plan version
    assert COUNTS_FILE in names
    assert not [p for p in opened if p.endswith("/" + SAMPLE_FILE)]


def test_spy_detects_an_open_of_a_forbidden_file(tmp_path: Path) -> None:
    """The spy itself: every route to open that the generators could use is recorded."""
    target = tmp_path / SPLIT_FILE
    target.write_bytes(b"{}")
    with spy_opens() as opened:
        open(target).close()
        io.open(target).close()
        target.open().close()
        target.read_bytes()
        target.read_text()
    assert len([p for p in opened if p.endswith("/" + SPLIT_FILE)]) >= 5


# ---------------------------------------------------------------- static scan


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


@pytest.mark.parametrize("module", WORKER_SAMPLE_MODULES, ids=lambda p: p.name)
def test_worker_sample_modules_never_name_the_split_file_or_attribute(module: Path) -> None:
    assert module.is_file()
    text = _text(module)
    assert SPLIT_FILE not in text and "worker_split" not in text


@pytest.mark.parametrize("module", SPLITTER_MODULES, ids=lambda p: p.name)
def test_splitter_modules_never_name_the_worker_sample_file_or_attribute(module: Path) -> None:
    assert module.is_file()
    text = _text(module)
    assert SAMPLE_FILE not in text and "worker_sample" not in text


def test_scan_finds_the_names_where_they_belong() -> None:
    """The scan is not vacuous: each name is found in the module set that owns it (shared generation.py)."""
    generation = _text(STUDY_SRC / "generation.py")
    assert SAMPLE_FILE in generation and SPLIT_FILE in generation
    assert "worker_sample" in _text(STUDY_SRC / "sampling.py")
