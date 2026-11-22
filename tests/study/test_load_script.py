"""Tests of ``scripts/load_study.py`` (task 6.18). Synthetic raw folder, no network."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

import load_study
from annotation_autopsy.ingest.study.docs import PinFile, write_document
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
