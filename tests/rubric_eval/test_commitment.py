"""Commitment_Record, release check and reveal check (Requirements 4.1 to 4.5), and the build script."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from annotation_autopsy.rubric_eval.commitment import (
    CommitmentError,
    StudyPaths,
    build_commitment,
    read_commitment,
    release_problems,
    reveal_problems,
    write_commitment,
)
from annotation_autopsy.rubric_eval.design_key import generate_nonce
from annotation_autopsy.rubric_eval.guideline import AGREED_RULES, build_plan, write_plan
from tests.rubric_eval.test_items import items_file_data

ROOT = Path(__file__).resolve().parents[2]
GUIDELINE = "\n".join(sentence for _, sentence in AGREED_RULES) + "\n"


def _paths(tmp_path: Path) -> StudyPaths:
    data, private = tmp_path / "repo" / "data" / "rubric_eval", tmp_path / "private"
    data.mkdir(parents=True)
    private.mkdir()
    (data / "rubric_guideline_v1.md").write_text(GUIDELINE, encoding="utf-8", newline="\n")
    write_plan(data / "plan_v1.json", build_plan(GUIDELINE))
    (data / "items_v1.json").write_text(json.dumps(items_file_data()))
    (data / "answer_sheet_r1.html").write_text("<!DOCTYPE html><p>synthetic sheet</p>\n")
    (private / "key.json").write_text('{"synthetic": "key"}\n')
    paths = StudyPaths(guideline=data / "rubric_guideline_v1.md", plan=data / "plan_v1.json", items=data / "items_v1.json",
                       sheet=data / "answer_sheet_r1.html", record=data / "commitment_r1.json",
                       design_key=private / "key.json", nonce=private / "nonce.txt")
    generate_nonce(paths.nonce, paths.record)
    write_commitment(paths, build_commitment(paths))
    return paths


def always(_path: Path) -> bool:
    return True


def test_record_holds_digests_only(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    text = paths.record.read_text()
    assert "synthetic" not in text and paths.nonce.read_text().strip() not in text
    assert set(json.loads(text)) == {"kind", "round", "items_sha256", "answer_sheet_sha256", "guideline_sha256", "key_commitment", "created_at"}


def test_release_check_passes_for_unchanged_committed_files(tmp_path: Path) -> None:
    assert release_problems(_paths(tmp_path), always) == []


@pytest.mark.parametrize("name", ["guideline", "items", "sheet"])
def test_release_check_names_each_changed_file(tmp_path: Path, name: str) -> None:
    paths = _paths(tmp_path)
    path = getattr(paths, name)
    path.write_bytes(path.read_bytes() + b" ")
    assert any(path.name in p and "differs from the Commitment_Record" in p for p in release_problems(paths, always))


def test_release_check_compares_the_plan_hash(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    data = json.loads(paths.plan.read_text())
    data["guideline_sha256"] = "0" * 64
    paths.plan.write_text(json.dumps(data))
    assert any("plan_v1.json records" in p for p in release_problems(paths, always))


def test_release_check_refuses_uncommitted_files(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    problems = release_problems(paths, lambda path: path != paths.record)
    assert problems == ["commitment_r1.json: not committed, or differs from its committed version"]


def test_no_second_record_and_no_new_nonce(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    with pytest.raises(CommitmentError, match="never replaced"):
        write_commitment(paths, build_commitment(paths))
    with pytest.raises(Exception, match="never replaced"):
        generate_nonce(paths.nonce, paths.record)


def test_reveal_needs_a_lock_and_checks_the_key_commitment(tmp_path: Path) -> None:
    paths = _paths(tmp_path)
    assert reveal_problems(paths, always, answer_locked=False) == ["the Answer_File is not locked, so the Design_Key is not revealed"]
    assert reveal_problems(paths, always, answer_locked=True) == []
    paths.design_key.write_text('{"synthetic": "changed key"}\n')
    assert reveal_problems(paths, always, answer_locked=True) == ["the revealed Design_Key and Nonce do not match the Key_Commitment"]


def test_script_builds_the_sheet_and_record_and_refuses_a_rebuild(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import rubric_make_sheet as script

    repo, private = tmp_path / "repo", tmp_path / "private"
    data = repo / "data" / "rubric_eval"
    data.mkdir(parents=True)
    private.mkdir()
    (data / "rubric_guideline_v1.md").write_text(GUIDELINE, encoding="utf-8", newline="\n")
    write_plan(data / "plan_v1.json", build_plan(GUIDELINE))
    (data / "items_v1.json").write_text(json.dumps(items_file_data()))
    (private / script.KEY_NAME).write_text('{"synthetic": "key"}\n')
    assert script.main(["build", "--private-folder", str(private), "--root", str(repo)]) == 0
    record = read_commitment(data / "commitment_r1.json")
    assert (data / "answer_sheet_r1.html").read_text().startswith("<!DOCTYPE html>")
    assert len(record.key_commitment) == 64 and (private / script.NONCE_NAME).exists()
    assert script.main(["build", "--private-folder", str(private), "--root", str(repo)]) == 3
    monkeypatch.setattr(script, "git_committed", lambda root: always)
    assert script.main(["verify", "--private-folder", str(private), "--root", str(repo)]) == 0


def test_script_refuses_a_private_folder_inside_the_repository(tmp_path: Path) -> None:
    import rubric_make_sheet as script

    inside = tmp_path / "repo" / "private"
    inside.mkdir(parents=True)
    assert script.main(["build", "--private-folder", str(inside), "--root", str(tmp_path / "repo")]) == 2
