"""Tests of ``scripts/validate_study.py`` (task 7.7). Synthetic dataset, injected git and clock, no network."""

from __future__ import annotations

import shutil
import subprocess
from collections.abc import Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pytest

import load_study
import validate_study
from annotation_autopsy.ingest.study.docs import DatasetRecord, read_document, write_document
from annotation_autopsy.ingest.study.snapshot import Inspection, os_inspect
from tests.study.test_load_script import ID, make_repo

REVISION = "a" * 40


def fake_clock() -> datetime:
    return datetime(2025, 1, 2, 3, 4, 5, tzinfo=timezone.utc)


def clean_git(args: Sequence[str]) -> str:
    return REVISION + "\n" if args[0] == "rev-parse" else ""


def dirty_git(args: Sequence[str]) -> str:
    return REVISION + "\n" if args[0] == "rev-parse" else " M src/annotation_autopsy/x.py\n"


def broken_git(args: Sequence[str]) -> str:
    raise subprocess.CalledProcessError(128, ["git", *args])


REASONS = [
    {"field": "instructions_ref", "reason": "not collected", "author_source": "paper section 2"},
    {"field": "label_type", "reason": "one label type only", "author_source": "paper section 2"},
]


def record_with_reasons(repo: Path) -> None:
    path = repo / "data" / "study_datasets" / ID / "dataset_record.json"
    data = read_document(path, DatasetRecord).model_dump(mode="json") | {"missing_reasons": REASONS}
    write_document(path, DatasetRecord.model_validate(data))


def loaded_repo(tmp_path: Path, **kwargs: Any) -> tuple[Any, Path]:
    env, repo = make_repo(tmp_path, **kwargs)
    record_with_reasons(repo)
    assert load_study.main(["--dataset-id", ID, "--root", str(repo)]) == 0
    return env, repo


def validate(repo: Path, git: Any = clean_git, *extra: str, inspect: Any = os_inspect) -> int:
    argv = ["--dataset-id", ID, "--root", str(repo), *extra]
    return validate_study.main(argv, git=git, now=fake_clock, inspect=inspect)


def reports(repo: Path) -> list[Path]:
    folder = repo / "data" / "processed" / ID
    return [folder / "validation_report.json", folder / "validation_report.md"]


def evidence_dir(repo: Path) -> Path:
    return repo / "results" / "study_datasets_validation"


def test_clean_run_publishes_evidence(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _, repo = loaded_repo(tmp_path)
    code = validate(repo)
    out = capsys.readouterr().out
    assert code == 0, out
    assert all(p.is_file() for p in reports(repo))
    assert (evidence_dir(repo) / f"{ID}_validation_evidence.json").is_file()
    assert (evidence_dir(repo) / f"{ID}_validation_evidence.md").is_file()
    assert "PUBLISHED" in out


def test_failed_check_exits_1_writes_reports_and_no_evidence(tmp_path: Path) -> None:
    _, repo = loaded_repo(tmp_path)
    (repo / "data" / "processed" / ID / "shared_table.csv").unlink()
    assert validate(repo) == 1
    assert all(p.is_file() for p in reports(repo))
    assert not evidence_dir(repo).exists()


def test_missing_loader_output_exits_2(tmp_path: Path) -> None:
    _, repo = loaded_repo(tmp_path)
    (repo / "data" / "processed" / ID / "load_checks.json").unlink()
    assert validate(repo) == 2
    assert not evidence_dir(repo).exists()


def test_bad_arguments_and_missing_documents_exit_2(tmp_path: Path) -> None:
    assert validate_study.main(["--root", str(tmp_path)]) == 2
    assert validate(tmp_path) == 2
    assert not (tmp_path / "data").exists()


def test_missing_raw_directory_exits_3(tmp_path: Path) -> None:
    _, repo = loaded_repo(tmp_path)
    shutil.rmtree(repo / "data" / "raw")
    assert validate(repo) == 3
    assert not (repo / "data" / "raw").exists()
    assert not evidence_dir(repo).exists()


def test_missing_raw_file_exits_2_and_removes_old_reports(tmp_path: Path) -> None:
    env, repo = loaded_repo(tmp_path)
    assert validate(repo) == 0
    (env.paths.raw_dir(ID) / "data" / "models.csv").unlink()
    assert validate(repo) == 2
    assert not any(p.exists() for p in reports(repo))


def test_raw_file_differs_from_pin_exits_4_and_removes_old_reports(tmp_path: Path) -> None:
    env, repo = loaded_repo(tmp_path)
    assert validate(repo) == 0
    raw = env.paths.raw_dir(ID) / "data" / "ratings.csv"
    raw.write_bytes(raw.read_bytes() + b"x\n")
    shutil.rmtree(evidence_dir(repo))
    assert validate(repo) == 4
    assert not any(p.exists() for p in reports(repo))
    assert not evidence_dir(repo).exists()


def test_input_changed_during_validation_exits_4(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _, repo = loaded_repo(tmp_path)
    real = validate_study.run_catalogue

    def altering(specs: Any, ctx: Any) -> Any:
        results = real(specs, ctx)
        with (ctx.processed_dir / "load_checks.json").open("ab") as handle:
            handle.write(b" ")
        return results

    monkeypatch.setattr(validate_study, "run_catalogue", altering)
    assert validate(repo) == 4
    assert not any(p.exists() for p in reports(repo))
    assert not evidence_dir(repo).exists()


@pytest.mark.parametrize("status", ["unconfirmed", "blocked"])
def test_licence_gate_refusal_exits_3(tmp_path: Path, status: str) -> None:
    _, repo = loaded_repo(tmp_path)
    folder = repo / "data" / "study_datasets" / ID
    record = folder / "dataset_record.json"
    record.write_text(record.read_text(encoding="utf-8").replace('"confirmed"', f'"{status}"'), encoding="utf-8")
    assert validate(repo) == 3
    assert not any(p.exists() for p in reports(repo))
    assert not evidence_dir(repo).exists()


def test_anchor_link_exits_3(tmp_path: Path) -> None:
    _, repo = loaded_repo(tmp_path)

    def inspector(path: Path) -> Inspection:
        real = os_inspect(path)
        return Inspection(real.exists, is_link=True, is_dir=real.is_dir) if path.name == "raw" else real

    assert validate(repo, inspect=inspector) == 3


@pytest.mark.parametrize("git", [dirty_git, broken_git])
def test_publish_refused_exits_3_and_leaves_evidence_unchanged(tmp_path: Path, git: Any) -> None:
    _, repo = loaded_repo(tmp_path)
    evidence_dir(repo).mkdir(parents=True)
    marker = evidence_dir(repo) / f"{ID}_validation_evidence.json"
    marker.write_bytes(b"old\n")
    assert validate(repo, git) == 3
    assert marker.read_bytes() == b"old\n"
    assert sorted(p.name for p in evidence_dir(repo).iterdir()) == [marker.name]
    assert all(p.is_file() for p in reports(repo))


def test_fixture_run_never_publishes(tmp_path: Path) -> None:
    _, repo = loaded_repo(tmp_path)
    assert validate(repo, clean_git, "--fixture-run") == 3
    assert not evidence_dir(repo).exists()
    assert all(p.is_file() for p in reports(repo))
