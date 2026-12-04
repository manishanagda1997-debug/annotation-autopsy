"""Tests of ``scripts/load_study.py`` (task 6.18). Synthetic raw folder, no network."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import load_study
from annotation_autopsy.ingest.study.archives import ArchiveFormatError
from annotation_autopsy.ingest.study.docs import PinFile, write_document
from annotation_autopsy.ingest.study.loader import LoadSummary
from annotation_autopsy.ingest.study.mobilejudgebench_pipeline import (
    ARCHIVE_READ_KEY,
    ArchiveMismatchError,
    MobileJudgeBenchLoadError,
    MobileJudgeBenchLoadResult,
)
from annotation_autopsy.ingest.study.paths import StudyPaths
from annotation_autopsy.ingest.study.script_steps import Settings
from annotation_autopsy.ingest.study.snapshot import Inspection, os_inspect
from tests.fixtures.study_synthetic import licence_entry_data, scope_decision, scope_file_data
from tests.support.study_loader_env import Env, build_env, toy_mapping
from tests.support.study_mapping import render_mapping
from tests.support.study_pin_digest import data_with_digest

ID = "toy"


def write_pin(env: Env, repo: Path, *, approved: bool = True, sizes: dict[str, bytes] | None = None) -> None:
    """Write the Pin_File of the env's entries; ``sizes`` re-pins the named paths to the given bytes."""
    data: dict[str, Any] = env.pin.model_dump(mode="json")
    for entry in data["entries"]:
        entry["url"] = "https://example.invalid/" + entry["path"]
        entry["sha256_label"] = "computed_by_download"
        entry["url_check"] = "no_query"
        if sizes and entry["path"] in sizes:
            entry["size"], entry["sha256"] = len(sizes[entry["path"]]), hashlib.sha256(sizes[entry["path"]]).hexdigest()
    if approved:
        data["status"] = "approved"
        data["approval"] = {"by": "owner", "date": "2025-01-01", "approved_revision": data["revision"],
                            "confirmed_query_urls": []}
        data = data_with_digest(data)
    write_document(repo / "data" / "study_datasets" / ID / "pin_file.json", PinFile.model_validate(data))


def make_repo(tmp_path: Path, *, status: str = "confirmed", approved: bool = True) -> tuple[Env, Path]:
    repo = tmp_path / "repo"
    env = build_env(repo)
    folder = repo / "data" / "study_datasets" / ID
    entry = licence_entry_data(status=status, covers=["main", "model_evaluation"])
    record_data = env.record.model_dump(mode="json") | {"licence_entries": [entry]}
    from annotation_autopsy.ingest.study.docs import DatasetRecord

    write_document(folder / "dataset_record.json", DatasetRecord.model_validate(record_data))
    files = [
        scope_file_data(path=e.path, group="main" if "ratings" in e.path else "model_evaluation",
                        format="csv", delimiter=",", licence_entries=["synthetic-entry-1"])
        for e in env.pin.entries
    ]
    write_document(folder / "scope_decision.json", scope_decision(files=files))
    write_pin(env, repo, approved=approved)
    (folder / "field_mapping.md").write_bytes(render_mapping(toy_mapping()).encode("utf-8"))
    return env, repo


def run(repo: Path, *extra: str, inspect: Any = os_inspect) -> int:
    return load_study.main(["--dataset-id", ID, "--root", str(repo), *extra], inspect=inspect)


def processed(repo: Path) -> Path:
    return repo / "data" / "processed" / ID


def test_success_writes_tables_and_research_file(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, repo = make_repo(tmp_path)
    assert run(repo) == 0
    out = processed(repo)
    assert (out / "shared_table.csv").is_file() and (out / "load_checks.json").is_file()
    assert (out / "toy_attributes_research_only.csv").is_file()
    assert "OK shared_table.csv" in capsys.readouterr().out


def test_bad_arguments_and_missing_documents_exit_2(tmp_path: Path) -> None:
    assert load_study.main(["--root", str(tmp_path)]) == 2
    assert load_study.main(["--dataset-id", "../x", "--root", str(tmp_path)]) == 2
    assert load_study.main(["--dataset-id", ID, "--root", str(tmp_path)]) == 2
    assert not (tmp_path / "data").exists()


def test_invalid_mapping_exits_2_and_writes_nothing(tmp_path: Path) -> None:
    _, repo = make_repo(tmp_path)
    (repo / "data" / "study_datasets" / ID / "field_mapping.md").write_bytes(b"not a mapping\n")
    assert run(repo) == 2
    assert not processed(repo).exists()


def test_header_problem_exits_2(tmp_path: Path) -> None:
    env, repo = make_repo(tmp_path)
    raw = env.paths.raw_dir(ID) / "data" / "ratings.csv"
    body = raw.read_bytes().replace(b"rater,item", b"rater,itemx", 1)
    raw.write_bytes(body)
    write_pin(env, repo, sizes={"data/ratings.csv": body})  # only the header is wrong
    assert run(repo) == 2
    assert not (processed(repo) / "shared_table.csv").exists()


def test_licence_not_cleared_exits_3(tmp_path: Path) -> None:
    _, repo = make_repo(tmp_path, status="unconfirmed")
    assert run(repo) == 3
    assert not processed(repo).exists()


def test_unapproved_pin_exits_3(tmp_path: Path) -> None:
    _, repo = make_repo(tmp_path, approved=False)
    assert run(repo) == 3
    assert not processed(repo).exists()


def test_missing_raw_directory_exits_3_and_creates_nothing(tmp_path: Path) -> None:
    """Scenario 1: no data/raw/ at all. The anchor check refuses (exit 3)."""
    _, repo = make_repo(tmp_path)
    import shutil

    shutil.rmtree(repo / "data" / "raw")
    assert run(repo) == 3
    assert not (repo / "data" / "raw").exists() and not processed(repo).exists()


def test_link_at_anchor_exits_3(tmp_path: Path) -> None:
    _, repo = make_repo(tmp_path)

    def inspector(path: Path) -> Inspection:
        real = os_inspect(path)
        if path.name == "raw":
            return Inspection(real.exists, is_link=True, is_dir=real.is_dir)
        return real

    assert run(repo, inspect=inspector) == 3
    assert not processed(repo).exists()


def test_raw_file_differs_from_pin_exits_4(tmp_path: Path) -> None:
    """Scenario 3: the file is present but its contents differ from the pin (exit 4)."""
    env, repo = make_repo(tmp_path)
    raw = env.paths.raw_dir(ID) / "data" / "ratings.csv"
    raw.write_bytes(raw.read_bytes() + b"w09,t9,qa,x,yes,y,1,F,D-1,z,m\n")
    assert run(repo) == 4
    assert not processed(repo).exists()


def test_pinned_file_missing_from_existing_raw_directory_exits_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Scenario 2: data/raw/ exists, a Pin_File file is absent (exit 2, a missing input)."""
    env, repo = make_repo(tmp_path)
    (env.paths.raw_dir(ID) / "data" / "models.csv").unlink()
    assert (repo / "data" / "raw").is_dir()
    assert run(repo) == 2
    assert "raw file is missing" in capsys.readouterr().err
    assert not processed(repo).exists()


def test_other_dataset_never_reads_archives_and_gets_no_archive_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(*_args: object) -> None:
        raise AssertionError("the archive read runs for mobilejudgebench only")

    monkeypatch.setattr(load_study, "read_sampled_archives", refuse)
    _, repo = make_repo(tmp_path)
    assert run(repo) == 0
    document = json.loads((processed(repo) / "load_checks.json").read_text(encoding="utf-8"))
    assert not any(key.startswith("mobilejudgebench") for key in document["counts"])
    assert ARCHIVE_READ_KEY not in document


# ------------------------------------------------------------ MobileJudgeBench archive read (task 18.13)

MJB = "mobilejudgebench"
SHORTFALL_ID = "spa_bench/synthetic-agent/SynShortfallTask"
LOADED_ID = "android_world/synthetic-agent/SynLoadedTask"


def _mjb_result() -> MobileJudgeBenchLoadResult:
    return MobileJudgeBenchLoadResult(
        trajectory_ids=(LOADED_ID,),
        model_inputs=((LOADED_ID, {"goal": "synthetic goal", "elements": None}),),
        expected_members=4,
        opened_members=4,
        shortfall_ids=(SHORTFALL_ID,),
        shortfall_reasons=((SHORTFALL_ID, "model_input_incomplete"),),
    )


def _mjb_settings(root: Path) -> Settings:
    folder = root / "data" / "study_datasets" / MJB
    return Settings(MJB, root, folder / "pin_file.json", folder / "field_mapping.md")


def _patch_mjb_steps(monkeypatch: pytest.MonkeyPatch, output: Path, calls: list[str]) -> None:
    documents = SimpleNamespace(record=None, scope=None, pin=None, mapping=None, collect=())
    monkeypatch.setattr(load_study, "read_documents", lambda _settings: documents)
    monkeypatch.setattr(load_study, "check_paths", lambda _documents: None)
    monkeypatch.setattr(load_study, "check_gates", lambda _documents: None)
    monkeypatch.setattr(load_study, "check_anchor", lambda *_args: None)
    monkeypatch.setattr(load_study, "build_eligibility", lambda *_args: None)

    def fake_load(_settings: Settings, _documents: object) -> LoadSummary:
        calls.append("load")
        output.mkdir(parents=True, exist_ok=True)
        (output / "load_checks.json").write_text(json.dumps({"counts": {"shared_rows": 3}, "tables": []}), encoding="utf-8")
        return LoadSummary(MJB, output, ("load_checks.json",), {"shared_rows": 3}, {})

    monkeypatch.setattr(load_study, "_load", fake_load)


def test_mobilejudgebench_load_writes_archive_counts_and_prints_no_ids(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "data" / "processed" / MJB
    calls: list[str] = []
    _patch_mjb_steps(monkeypatch, output, calls)
    monkeypatch.setattr(load_study, "read_sampled_archives", lambda *_args: calls.append("archives") or _mjb_result())

    assert load_study._run(_mjb_settings(tmp_path), os_inspect) == 0

    assert calls == ["archives", "load"]  # the read-only archive step runs before anything is written
    document = json.loads((output / "load_checks.json").read_text(encoding="utf-8"))
    counts = document["counts"]
    assert counts["shared_rows"] == 3  # the loader's counts are kept
    assert counts["mobilejudgebench.permitted_members.expected"] == 4
    assert counts["mobilejudgebench.permitted_members.opened"] == 4
    assert counts["mobilejudgebench.trajectories_loaded"] == 1
    assert counts["mobilejudgebench.trajectory_shortfalls"] == 1
    assert counts["mobilejudgebench.model_input_image_fields"] == 0
    assert counts["mobilejudgebench.shortfall_reason.model_input_incomplete"] == 1
    assert document[ARCHIVE_READ_KEY] == {"shortfalls": [{"trajectory_id": SHORTFALL_ID, "reason": "model_input_incomplete"}]}
    printed = capsys.readouterr()
    assert "count mobilejudgebench.trajectories_loaded: 1" in printed.out
    for text in (SHORTFALL_ID, LOADED_ID, "SynShortfallTask", "SynLoadedTask", "synthetic goal"):
        assert text not in printed.out and text not in printed.err


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (MobileJudgeBenchLoadError("the Dataset_Record archive IDs differ from the sampled trajectory IDs"), 2),
        (ArchiveFormatError("archive synthetic.tar: expected tar, the file has a gzip header"), 2),
        (ArchiveMismatchError("an approved archive differs from its recorded size or SHA-256"), 4),
    ],
    ids=("record-mismatch", "wrong-format", "hash-mismatch"),
)
def test_refused_archive_read_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception, code: int
) -> None:
    output = tmp_path / "data" / "processed" / MJB
    calls: list[str] = []
    _patch_mjb_steps(monkeypatch, output, calls)
    monkeypatch.setattr(load_study, "sampled_trajectory_ids", lambda *_args: [LOADED_ID])
    monkeypatch.setattr(load_study, "raw_root", lambda *_args: tmp_path)

    def refuse(*_args: object) -> None:
        raise error

    monkeypatch.setattr(load_study, "sampled_archives", refuse)
    monkeypatch.setattr(load_study, "build_settings", lambda *_args: _mjb_settings(tmp_path))

    assert load_study.main(["--dataset-id", MJB, "--root", str(tmp_path)], inspect=os_inspect) == code
    assert calls == [] and not output.exists()


def _copy_committed_sample(root: Path) -> Path:
    paths = StudyPaths(root)
    real = StudyPaths(load_study.REPO_ROOT)
    version = load_study.MOBILEJUDGEBENCH_PLAN_VERSION
    for source, target in (
        (real.plan_version_folder(MJB, version) / "sampling_plan.json", paths.plan_version_folder(MJB, version) / "sampling_plan.json"),
        (real.samples_version_folder(MJB, version) / "task_sample.json", paths.samples_version_folder(MJB, version) / "task_sample.json"),
    ):
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(source.read_bytes())
    return paths.samples_version_folder(MJB, version) / "task_sample.json"


def test_sampled_ids_come_from_the_committed_sample(tmp_path: Path) -> None:
    _copy_committed_sample(tmp_path)

    ids = load_study.sampled_trajectory_ids(StudyPaths(tmp_path), MJB)

    assert len(ids) == 24 and len(set(ids)) == 24


@pytest.mark.parametrize("field", ["plan_sha256", "plan_version", "seed"])
def test_sample_that_differs_from_the_plan_is_refused(tmp_path: Path, field: str) -> None:
    sample_path = _copy_committed_sample(tmp_path)
    payload = json.loads(sample_path.read_text(encoding="utf-8"))
    payload[field] = 999 if field == "seed" else "synthetic-other"
    sample_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(load_study.Stop) as caught:
        load_study.sampled_trajectory_ids(StudyPaths(tmp_path), MJB)
    assert caught.value.code == 2


def test_sample_with_a_repeated_id_is_refused(tmp_path: Path) -> None:
    sample_path = _copy_committed_sample(tmp_path)
    payload = json.loads(sample_path.read_text(encoding="utf-8"))
    payload["tasks"].append(payload["tasks"][0])
    sample_path.write_text(json.dumps(payload), encoding="utf-8")

    with pytest.raises(load_study.Stop) as caught:
        load_study.sampled_trajectory_ids(StudyPaths(tmp_path), MJB)
    assert caught.value.code == 2


def test_the_three_raw_scenarios_give_three_distinct_codes(tmp_path: Path) -> None:
    import shutil

    codes = []
    for name in ("no_directory", "missing_file", "differs"):
        env, repo = make_repo(tmp_path / name)
        raw = env.paths.raw_dir(ID) / "data" / "ratings.csv"
        if name == "no_directory":
            shutil.rmtree(repo / "data" / "raw")
        elif name == "missing_file":
            raw.unlink()
        else:
            raw.write_bytes(raw.read_bytes() + b"extra\n")
        codes.append(run(repo))
    assert codes == [3, 2, 4]
