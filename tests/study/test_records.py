"""Tests for generation records and the shared generation core (task 8.6)."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import annotation_autopsy.ingest.study.generation as generation
from annotation_autopsy.ingest.study.generation import (
    GenerationError,
    GenerationSpec,
    owned_files,
    route_from_record,
    run_generation,
)
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.records import (
    GenerationRecord,
    RecordEntry,
    RecordError,
    read_record,
    record_bytes,
    write_record,
)
from tests.fixtures import study_synthetic as fx

DS = "ds1"
REV = "a" * 40
PLAN_SHA = "b" * 64
PLAN_FILE = f"data/study_datasets/{DS}/plans/sampling-v1/sampling_plan.json"


def now() -> datetime:
    return datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def git_runner(status: str = "", revision: str = REV):
    calls: list[list[str]] = []

    def run(args):
        calls.append(list(args))
        return revision + "\n" if args[0] == "rev-parse" else status

    run.calls = calls  # type: ignore[attr-defined]
    return run


def spec(kind: str = "worker_file", route: str | None = "hash_only", version: str = "sampling-v1", **kw) -> GenerationSpec:
    return GenerationSpec(kind, DS, version, PLAN_FILE, PLAN_SHA, 7, route, **kw)  # type: ignore[arg-type]


def record(**kw) -> GenerationRecord:
    base = dict(
        dataset_id=DS, plan_version="sampling-v1", plan_sha256=PLAN_SHA, generation_base_revision=REV,
        generated_at_utc="2025-01-02T03:04:05Z", entries=(RecordEntry("a.json", "c" * 64, 7),),
    )
    base.update(kw)
    return GenerationRecord(**base)  # type: ignore[arg-type]


def test_record_shape_and_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "hash_record.json"
    write_record(path, record())
    raw = path.read_bytes()
    assert raw.endswith(b"\n") and b"\r" not in raw and not raw.startswith(b"\xef\xbb\xbf")
    payload = json.loads(raw)
    assert set(payload) == {
        "schema_version", "dataset_id", "plan_version", "plan_sha256",
        "generation_base_revision", "generated_at_utc", "entries",
    }
    assert payload["entries"] == [{"file": "a.json", "sha256": "c" * 64, "seed": 7}]
    assert read_record(path) == record()


def test_read_record_accepts_the_dices_record_shape(tmp_path: Path) -> None:
    path = tmp_path / "r.json"
    path.write_text(json.dumps({
        "schema_version": 1, "generation_base_revision": REV, "generated_at_utc": "2025-01-02T03:04:05Z",
        "entries": [{"file": "dices350_worker_split.json", "sha256": "d" * 64, "seed": 3}],
    }), encoding="utf-8")
    parsed = read_record(path)
    assert parsed.plan_version is None and parsed.entry_for("dices350_worker_split.json") is not None


@pytest.mark.parametrize(
    "bad",
    [
        record(entries=()),
        record(entries=(RecordEntry("sub/a.json", "c" * 64, 7),)),
        record(entries=(RecordEntry("a.json", "xyz", 7),)),
        record(entries=(RecordEntry("a.json", "c" * 64, True),)),
        record(entries=(RecordEntry("a.json", "c" * 64, 1), RecordEntry("a.json", "c" * 64, 1))),
        record(generation_base_revision="HEAD"),
        record(plan_version="v1"),
        record(plan_sha256=None),
    ],
)
def test_malformed_records_are_refused(bad: GenerationRecord) -> None:
    with pytest.raises((RecordError, ValueError)):
        record_bytes(bad)


def test_write_record_refuses_other_file_names(tmp_path: Path) -> None:
    with pytest.raises(RecordError):
        write_record(tmp_path / "notes.json", record())


def test_read_record_refuses_garbage(tmp_path: Path) -> None:
    path = tmp_path / "hash_record.json"
    path.write_text("[1]", encoding="utf-8")
    with pytest.raises(RecordError):
        read_record(path)


@given(st.integers(min_value=0, max_value=2**31), st.binary(max_size=40))
def test_record_round_trip_property(seed: int, content: bytes) -> None:
    entry = RecordEntry("x.json", hashlib.sha256(content).hexdigest(), seed)
    original = record(entries=(entry,))
    import tempfile

    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "sample_generation_record.json"
        write_record(path, original)
        assert read_record(path) == original


def test_missing_basis_refused() -> None:
    with pytest.raises(GenerationError):
        route_from_record(None)
    group = fx.dataset_record(worker_id_basis=fx.group_level_basis_data())
    with pytest.raises(GenerationError, match="Worker_ID_Basis"):
        route_from_record(group)


def test_default_route_is_hash_only() -> None:
    assert route_from_record(fx.dataset_record()) == "hash_only"


def test_owned_paths_by_kind_and_route(tmp_path: Path) -> None:
    layout = StudyPaths(tmp_path)
    plans = tmp_path / "data/study_datasets" / DS / "plans" / "sampling-v1"
    hashed = owned_files(layout, spec("worker_file", "hash_only"))
    assert set(hashed.data) == {"worker_sample.json", "worker_counts.json"}
    assert all(p.parent == tmp_path / "data/processed" / DS / "sampling-v1" for p in hashed.data.values())
    assert hashed.record == plans / "hash_record.json"
    committed = owned_files(layout, spec("worker_file", "committed"))
    assert all(p.parent == tmp_path / "data/samples" / DS / "sampling-v1" for p in committed.data.values())
    assert committed.record == plans / "split_generation_record.json"
    tasks = owned_files(layout, spec("task_sample", None, include_final_comparison=True))
    assert set(tasks.data) == {"task_sample.json", "final_comparison_sample.json"}
    assert tasks.record == plans / "sample_generation_record.json"
    split = owned_files(layout, spec("splitter", "committed", version="split-v1"))
    assert split.data["worker_split.json"] == tmp_path / "data/cohorts" / DS / "split-v1" / "worker_split.json"
    with pytest.raises(GenerationError):
        owned_files(layout, spec("splitter", None, version="split-v1"))


def files() -> dict[str, bytes]:
    return {"worker_sample.json": b"s\n", "worker_counts.json": b"c\n"}


def test_run_writes_data_then_record_and_hashes(tmp_path: Path) -> None:
    layout = StudyPaths(tmp_path)
    git = git_runner()
    result = run_generation(layout, spec(), git, now, files)
    assert [p.read_bytes() for p in result.data_paths] == [b"s\n", b"c\n"]
    parsed = read_record(result.record_path)
    assert parsed.generation_base_revision == REV and parsed.generated_at_utc == "2025-01-02T03:04:05Z"
    assert parsed.entry_for("worker_counts.json").sha256 == hashlib.sha256(b"c\n").hexdigest()  # type: ignore[union-attr]
    assert git.calls[0][:2] == ["status", "--porcelain=v1"]  # guard first, then revision
    assert git.calls[-1] == ["rev-parse", "HEAD"]


def test_existing_owned_path_refused_and_named_nothing_written(tmp_path: Path) -> None:
    layout = StudyPaths(tmp_path)
    existing = owned_files(layout, spec()).data["worker_counts.json"]
    existing.parent.mkdir(parents=True)
    existing.write_bytes(b"old")
    with pytest.raises(GenerationError) as info:
        run_generation(layout, spec(), git_runner(), now, files)
    assert existing.as_posix() in info.value.paths
    assert existing.read_bytes() == b"old"
    assert not owned_files(layout, spec()).record.exists()


def test_files_of_another_generator_do_not_block(tmp_path: Path) -> None:
    layout = StudyPaths(tmp_path)
    other = owned_files(layout, spec("task_sample", None))
    other.record.parent.mkdir(parents=True)
    other.record.write_text("{}", encoding="utf-8")
    run_generation(layout, spec(), git_runner(), now, files)
    assert other.record.read_text(encoding="utf-8") == "{}"


def test_guard_refusal_writes_nothing(tmp_path: Path) -> None:
    dirty = " M src/annotation_autopsy/x.py\0"
    with pytest.raises(GenerationError, match="x.py"):
        run_generation(StudyPaths(tmp_path), spec(), git_runner(status=dirty), now, files)
    assert not (tmp_path / "data").exists()


def test_git_failure_refuses(tmp_path: Path) -> None:
    def broken(args):
        raise OSError("no git")

    with pytest.raises(GenerationError):
        run_generation(StudyPaths(tmp_path), spec(), broken, now, files)
    assert not (tmp_path / "data").exists()


def test_revision_is_read_before_compute_and_any_write(tmp_path: Path) -> None:
    order: list[str] = []
    git = git_runner()

    def compute() -> dict[str, bytes]:
        order.append("compute")
        assert git.calls[-1] == ["rev-parse", "HEAD"]
        return files()

    run_generation(StudyPaths(tmp_path), spec(), git, now, compute)
    assert order == ["compute"]


def test_wrong_file_set_refused(tmp_path: Path) -> None:
    with pytest.raises(GenerationError):
        run_generation(StudyPaths(tmp_path), spec(), git_runner(), now, lambda: {"worker_sample.json": b"s"})
    assert not (tmp_path / "data").exists()


@pytest.mark.parametrize("fail_on", [1, 2, 3])
def test_injected_write_failure_cleans_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, fail_on: int) -> None:
    layout = StudyPaths(tmp_path)
    real = generation.write_bytes_atomic
    count = {"n": 0}

    def flaky(dest: Path, data: bytes) -> None:
        count["n"] += 1
        if count["n"] == fail_on:
            raise OSError("disk full")
        real(dest, data)

    monkeypatch.setattr(generation, "write_bytes_atomic", flaky)
    if fail_on == 3:  # fail on the record: records go through records.write_record
        import annotation_autopsy.ingest.study.records as records_module

        monkeypatch.setattr(records_module, "write_bytes_atomic", flaky)
        monkeypatch.setattr(generation, "write_bytes_atomic", real)
        count["n"] = 2
    with pytest.raises(OSError):
        run_generation(layout, spec(), git_runner(), now, files)
    leftovers = [p for p in tmp_path.rglob("*") if p.is_file() or p.is_dir()]
    assert leftovers == []


def test_pre_existing_folders_are_kept_on_failure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    layout = StudyPaths(tmp_path)
    keep = layout.plan_version_folder(DS, "sampling-v1")
    keep.mkdir(parents=True)

    def boom(dest: Path, data: bytes) -> None:
        raise OSError("boom")

    monkeypatch.setattr(generation, "write_bytes_atomic", boom)
    with pytest.raises(OSError):
        run_generation(layout, spec(), git_runner(), now, files)
    assert keep.is_dir() and list(keep.iterdir()) == []
    assert not (tmp_path / "data" / "processed").exists()
