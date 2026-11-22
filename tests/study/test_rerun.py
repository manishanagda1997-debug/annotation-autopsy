"""Verification rerun (task 8.16): ``generation.verify_generation`` and ``scripts/verify_study_generation.py``.

Synthetic roots only, a fake git and a fixed clock. The rerun regenerates into a temporary folder outside
the repository, compares bytes and SHA-256 with the files and records on disk, and deletes the folder.
"""

from __future__ import annotations

import hashlib
import json
import tempfile
from pathlib import Path
from typing import Any

import pytest
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

import verify_study_generation
from annotation_autopsy.ingest.study.docs import SamplingPlan, SplitPlan, write_document
from annotation_autopsy.ingest.study import generation
from annotation_autopsy.ingest.study.download import PinEntry, RawProblem
from annotation_autopsy.ingest.study.generation import GenerationError, GroupLevelStop, verify_generation
from annotation_autopsy.ingest.study.paths import StudyPaths
from tests.fixtures import study_synthetic as fx
from tests.study.test_generator_scripts import (
    DS,
    GROUP_DS,
    RAW_BYTES,
    RAW_PATH,
    ROUTES,
    SAMPLING,
    SPLIT,
    _now,
    build_root,
    clean_git,
    dirty_git,
    folder,
    raw_file,
    run_sample,
    run_split,
    run_workers,
    sampling_plan_path,
    snapshot,
    version_paths,
)

KINDS = {"sample": "task_sample", "workers": "worker_file", "split": "splitter"}
VERSIONS = {"sample": SAMPLING, "workers": SAMPLING, "split": SPLIT}
DATA_KEYS = {"sample": ["task_sample"], "workers": ["worker_sample", "worker_counts"], "split": ["split"]}
RECORD_KEYS = {"sample": "sample_record", "workers": "worker_record", "split": "split_record"}


def generate_all(root: Path) -> None:
    assert run_sample(root) == 0 and run_workers(root) == 0 and run_split(root) == 0


def rerun(root: Path, generator: str, git: Any = clean_git, ds: str = DS) -> int:
    args = ["--generator", generator, "--dataset-id", ds, "--plan-version", VERSIONS[generator], "--root", str(root)]
    return verify_study_generation.main(args, git=git, now=_now)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@pytest.fixture
def temp_folders(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    """Every folder ``tempfile.mkdtemp`` makes during the test, so a test can check that it is gone."""
    made: list[Path] = []
    real = tempfile.mkdtemp

    def recording(*a: Any, **k: Any) -> str:
        path = real(*a, **k)
        made.append(Path(path))
        return path

    monkeypatch.setattr(tempfile, "mkdtemp", recording)
    return made


# ---------------------------------------------------------------- match, read-only, temp folder


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("generator", sorted(KINDS))
def test_rerun_matches_and_leaves_the_repository_unchanged(
    tmp_path: Path, route: str, generator: str, temp_folders: list[Path], capsys: pytest.CaptureFixture[str]
) -> None:
    build_root(tmp_path, route=route)
    generate_all(tmp_path)
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, generator) == 0
    out = capsys.readouterr()
    paths = version_paths(tmp_path, route)
    assert snapshot(tmp_path) == before
    for key in DATA_KEYS[generator]:
        assert f"MATCH {paths[key].relative_to(tmp_path).as_posix()} sha256 {sha(paths[key].read_bytes())}" in out.out
    assert out.err == ""
    assert len(temp_folders) == 1 and not temp_folders[0].exists()
    assert not temp_folders[0].resolve().is_relative_to(tmp_path.resolve())


def test_rerun_does_not_ask_git_about_records(tmp_path: Path) -> None:
    """Untracked records between runs are normal: only the guard's status call is made, never a log or show."""
    build_root(tmp_path)
    generate_all(tmp_path)
    calls: list[tuple[str, ...]] = []

    def git(args: Any) -> str:
        calls.append(tuple(args))
        return clean_git(args)

    assert rerun(tmp_path, "sample", git=git) == 0
    assert {c[0] for c in calls} <= {"status", "rev-parse"}


# ---------------------------------------------------------------- mismatch


@pytest.mark.parametrize("generator", sorted(KINDS))
def test_altered_data_file_names_file_and_both_hashes(tmp_path: Path, generator: str, capsys: pytest.CaptureFixture[str], temp_folders: list[Path]) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    paths = version_paths(tmp_path, "hash_only")
    target = paths[DATA_KEYS[generator][0]]
    good = target.read_bytes()
    target.write_bytes(good + b" ")
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, generator) == 4
    err = capsys.readouterr().err
    assert "MISMATCH" in err and target.relative_to(tmp_path).as_posix() in err
    assert f"expected sha256 {sha(good)}" in err and f"observed {sha(good + b' ')}" in err
    assert snapshot(tmp_path) == before
    assert not temp_folders[0].exists()


def test_altered_record_hash_is_a_mismatch_even_if_the_file_is_right(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    paths = version_paths(tmp_path, "hash_only")
    record = json.loads(paths["sample_record"].read_text(encoding="utf-8"))
    record["entries"][0]["sha256"] = "0" * 64
    paths["sample_record"].write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8", newline="\n")
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, "sample") == 4
    err = capsys.readouterr().err
    assert "task_sample.json" in err and f"expected sha256 {'0' * 64}" in err and f"observed {sha(paths['task_sample'].read_bytes())}" in err
    assert snapshot(tmp_path) == before


@pytest.mark.parametrize("what", ["file", "record"])
def test_missing_file_or_record_is_a_mismatch(tmp_path: Path, what: str, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    paths = version_paths(tmp_path, "hash_only")
    paths["task_sample" if what == "file" else "sample_record"].unlink()
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, "sample") == 4
    err = capsys.readouterr().err
    assert "task_sample.json" in err and "missing" in err
    assert snapshot(tmp_path) == before


def test_results_carry_the_three_hashes(tmp_path: Path) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    paths = version_paths(tmp_path, "hash_only")
    results = verify_generation("task_sample", StudyPaths(tmp_path), clean_git, DS, SAMPLING, _now)
    [result] = results
    good = sha(paths["task_sample"].read_bytes())
    assert result.matches and (result.expected_sha256, result.regenerated_sha256, result.disk_sha256) == (good, good, good)


# ---------------------------------------------------------------- guard, errors, splitter (R20.29)


@pytest.mark.parametrize("generator", sorted(KINDS))
def test_rerun_applies_the_same_guard(tmp_path: Path, generator: str, capsys: pytest.CaptureFixture[str], temp_folders: list[Path]) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, generator, git=dirty_git(" M", sampling_plan_path())) == 3
    assert sampling_plan_path() in capsys.readouterr().err
    assert snapshot(tmp_path) == before and not temp_folders[0].exists()


def test_a_record_at_its_exact_path_does_not_block_the_rerun(tmp_path: Path) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    record = version_paths(tmp_path, "hash_only")["sample_record"].relative_to(tmp_path).as_posix()
    assert rerun(tmp_path, "sample", git=dirty_git("??", record)) == 0
    assert rerun(tmp_path, "sample", git=dirty_git(" M", record)) == 0


@pytest.mark.parametrize("damage", ["changed", "missing", "no_record"])
def test_splitter_rerun_checks_the_worker_count_file_first(
    tmp_path: Path, damage: str, capsys: pytest.CaptureFixture[str], temp_folders: list[Path]
) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    paths = version_paths(tmp_path, "hash_only")
    if damage == "changed":
        paths["worker_counts"].write_bytes(paths["worker_counts"].read_bytes() + b" ")
    elif damage == "missing":
        paths["worker_counts"].unlink()
    else:
        paths["worker_record"].unlink()
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, "split") == 4
    err = capsys.readouterr().err
    assert "Worker_Count_File problem" in err and "MISMATCH" not in err
    assert ("expected" in err and "observed" in err) if damage == "changed" else "missing" in err
    assert snapshot(tmp_path) == before and not temp_folders[0].exists()


def test_input_error_removes_the_temp_folder_and_writes_nothing(tmp_path: Path, temp_folders: list[Path]) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    (tmp_path / "data" / "processed" / DS / "shared_table.csv").unlink()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, "sample") == 2
    assert snapshot(tmp_path) == before and not temp_folders[0].exists()


def test_group_level_dataset_workers_rerun_prints_the_statement(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    build_root(tmp_path, ds=GROUP_DS, group_level=True)
    capsys.readouterr()
    assert rerun(tmp_path, "workers", ds=GROUP_DS) == 0
    assert "Group_Level_Dataset" in capsys.readouterr().out
    with pytest.raises(GroupLevelStop):
        verify_generation("worker_file", StudyPaths(tmp_path), clean_git, GROUP_DS, SAMPLING, _now)


# ---------------------------------------------------------------- raw-file re-verification (design step 2)


def load_checks_text(root: Path) -> str:
    return (root / "data" / "processed" / DS / "load_checks.json").read_text(encoding="utf-8")


def test_the_rerun_calls_verify_raw_with_the_approved_pin_entries_anchor_and_raw_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, temp_folders: list[Path]
) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    calls: list[tuple[Any, ...]] = []
    real = generation.verify_raw

    def spy(entries: Any, anchor: Path, root: Path, *rest: Any) -> Any:
        calls.append((list(entries), anchor, root, rest))
        assert not temp_folders  # the temporary folder does not exist yet
        return real(entries, anchor, root, *rest)

    monkeypatch.setattr(generation, "verify_raw", spy)
    assert rerun(tmp_path, "sample") == 0
    [(entries, anchor, root, rest)] = calls
    [entry] = entries
    assert isinstance(entry, PinEntry) and rest == ()
    assert (entry.path, entry.size, entry.sha256) == (RAW_PATH, len(RAW_BYTES), sha(RAW_BYTES))
    assert entry.pin_version == "pin-v1" and entry.revision == "a" * 40
    assert anchor == (tmp_path / "data" / "raw").resolve() and root == tmp_path / "data" / "raw" / DS
    assert len(temp_folders) == 1  # the rerun proceeded


@pytest.mark.parametrize("generator", sorted(KINDS))
@pytest.mark.parametrize("change", ["same_size", "longer"])
def test_a_raw_file_changed_after_loading_is_rejected_although_load_checks_says_pass(
    tmp_path: Path, generator: str, change: str, capsys: pytest.CaptureFixture[str], temp_folders: list[Path]
) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    assert '"raw_files_match_pin"' in load_checks_text(tmp_path) and '"pass"' in load_checks_text(tmp_path)
    changed = b"a,b\n9,9\n" if change == "same_size" else RAW_BYTES + b"x"
    raw_file(tmp_path).write_bytes(changed)
    assert '"pass"' in load_checks_text(tmp_path)  # the stored loader result still says pass
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, generator) == 4
    err = capsys.readouterr().err
    assert RAW_PATH in err and "sha256" in err and sha(changed) in err and "Raw_Files do not match the Pin_File" in err
    assert ("size" in err) == (change == "longer")
    assert snapshot(tmp_path) == before
    assert temp_folders == []  # no temporary folder was created


def test_a_missing_raw_file_exits_2_and_creates_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], temp_folders: list[Path]
) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    raw_file(tmp_path).unlink()
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, "sample") == 2
    err = capsys.readouterr().err
    assert RAW_PATH in err and "missing" in err
    assert snapshot(tmp_path) == before
    assert temp_folders == []


def test_a_raw_path_that_is_a_folder_exits_4(tmp_path: Path, capsys: pytest.CaptureFixture[str], temp_folders: list[Path]) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    raw_file(tmp_path).unlink()
    raw_file(tmp_path).mkdir()
    capsys.readouterr()
    assert rerun(tmp_path, "sample") == 4
    err = capsys.readouterr().err
    assert RAW_PATH in err and "not_file" in err
    assert temp_folders == []


@pytest.mark.parametrize(
    ("kinds", "code"),
    [(["missing"], 2), (["size"], 4), (["sha256"], 4), (["not_file"], 4), (["unsafe"], 3),
     (["missing", "size"], 4), (["missing", "unsafe"], 3), (["size", "unsafe"], 3)],
)
def test_problem_kinds_map_to_exit_codes_and_every_problem_file_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, kinds: list[str], code: int,
    capsys: pytest.CaptureFixture[str], temp_folders: list[Path],
) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    problems = [RawProblem(f"'data/file{i}.csv'", kind, "expected", "observed") for i, kind in enumerate(kinds)]
    monkeypatch.setattr(generation, "verify_raw", lambda *a, **k: problems)
    capsys.readouterr()
    before = snapshot(tmp_path)
    assert rerun(tmp_path, "sample") == code
    err = capsys.readouterr().err
    assert all(p.path in err and p.kind in err for p in problems)
    assert snapshot(tmp_path) == before and temp_folders == []


def test_a_pin_file_that_is_not_approved_is_refused_with_exit_3(tmp_path: Path, capsys: pytest.CaptureFixture[str], temp_folders: list[Path]) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    pin_path = folder(tmp_path) / "pin_file.json"
    data = json.loads(pin_path.read_text(encoding="utf-8"))
    data["status"] = "proposed"
    data["approval"] = {"by": None, "date": None, "approved_revision": None, "confirmed_query_urls": [], "approved_pin_sha256": None}
    pin_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")
    capsys.readouterr()
    assert rerun(tmp_path, "sample") == 3
    assert "Pin_File" in capsys.readouterr().err and temp_folders == []


PROPERTY_SETTINGS = settings(max_examples=10, deadline=None, suppress_health_check=[HealthCheck.function_scoped_fixture])
RECORD_STATES = ("", "??", "A ", " M", "M ")


def _git_with_record_state(status: str, record: str) -> Any:
    return clean_git if not status else dirty_git(status, record)


@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.parametrize("generator", sorted(KINDS))
@PROPERTY_SETTINGS
@given(
    task_seed=st.integers(0, 10_000),
    worker_seed=st.integers(0, 10_000),
    split_seed=st.integers(0, 10_000),
    status=st.sampled_from(RECORD_STATES),
    cut=st.integers(min_value=0, max_value=10_000),
    flip=st.integers(min_value=1, max_value=255),
)
def test_property_rerun_is_read_only_and_exact(
    route: str, generator: str, task_seed: int, worker_seed: int, split_seed: int, status: str, cut: int, flip: int
) -> None:
    """Property 23 (mechanism C): for any generated plan version the rerun matches every file, changes no
    repository file, deletes its temporary folder, gives the same result whether or not the records are
    committed, and names file, expected and observed SHA-256 when one data file is altered."""
    made: list[Path] = []
    real_mkdtemp = tempfile.mkdtemp

    def recording(*a: Any, **k: Any) -> str:
        made.append(Path(real_mkdtemp(*a, **k)))
        return str(made[-1])

    with tempfile.TemporaryDirectory(prefix="aa-prop23-") as raw:
        root = Path(raw)
        build_root(root, route=route)
        rewrite_seeds(root, task_seed, worker_seed, split_seed)
        generate_all(root)
        paths = version_paths(root, route)
        record_rel = paths[RECORD_KEYS[generator]].relative_to(root).as_posix()
        git = _git_with_record_state(status, record_rel)
        args = ["--generator", generator, "--dataset-id", DS, "--plan-version", VERSIONS[generator], "--root", str(root)]
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(tempfile, "mkdtemp", recording)
            before = snapshot(root)
            assert verify_study_generation.main(args, git=git, now=_now) == 0
            assert snapshot(root) == before
            assert len(made) == 1 and not made[0].exists()
            assert not made[0].resolve().is_relative_to(root.resolve())
            # alter one data file of this plan version: the rerun fails and names file and both hashes
            target = paths[DATA_KEYS[generator][-1]]
            good = target.read_bytes()
            index = cut % len(good)
            bad = good[:index] + bytes([good[index] ^ flip]) + good[index + 1 :]
            target.write_bytes(bad)
            altered = snapshot(root)
            assert verify_study_generation.main(args, git=git, now=_now) == 4
            assert snapshot(root) == altered
            assert len(made) == 2 and not made[1].exists()
        results = verify_generation(KINDS[generator], StudyPaths(root), git, DS, VERSIONS[generator], _now)
        by_name = {r.file: r for r in results}
        hit = by_name[target.name]
        assert not hit.matches and hit.regenerated_sha256 == sha(good) and hit.disk_sha256 == sha(bad)
        assert target.relative_to(root).as_posix() in hit.problems[0]
        assert f"expected sha256 {sha(good)}" in hit.problems[0] and f"observed {sha(bad)}" in hit.problems[0]
        assert all(r.matches for r in results if r.file != target.name)


def rewrite_seeds(root: Path, task_seed: int, worker_seed: int, split_seed: int) -> None:
    """Replace the committed plans with ones that differ only in their seeds."""
    task_plan = {
        "seed": task_seed, "sample_size": 4, "strata_fields": ["task_type"],
        "eligible_rule": {"require_fields": []}, "allocation": "equal", "development_splits": [],
    }
    sampling = fx.sampling_plan(
        dataset_id=DS, plan_version=SAMPLING, task_sample=task_plan,
        final_comparison_sample={"enabled": False, "final_splits": []},
        worker_sample={"seed": worker_seed, "per_group": {"low": 1, "medium": 1, "high": 1}},
    )
    split = fx.split_plan(dataset_id=DS, plan_version=SPLIT, sampling_plan_version=SAMPLING, seed=split_seed)
    plans = folder(root) / "plans"
    write_document(plans / SAMPLING / "sampling_plan.json", SamplingPlan.model_validate(sampling.model_dump(mode="json")))
    write_document(plans / SPLIT / "split_plan.json", SplitPlan.model_validate(split.model_dump(mode="json")))


def test_a_temp_folder_inside_the_repository_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    build_root(tmp_path)
    generate_all(tmp_path)
    inside = tmp_path / "scratch"
    inside.mkdir()
    monkeypatch.setattr(tempfile, "mkdtemp", lambda *a, **k: str(inside))
    before = snapshot(tmp_path)
    with pytest.raises(GenerationError, match="inside the repository"):
        verify_generation("task_sample", StudyPaths(tmp_path), clean_git, DS, SAMPLING, _now)
    assert not inside.exists()  # the folder made by mkdtemp is removed again
    assert {k: v for k, v in snapshot(tmp_path).items()} == before
