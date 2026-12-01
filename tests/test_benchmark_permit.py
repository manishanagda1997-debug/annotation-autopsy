"""Property 27: the gold write gate, and the permit-gated store (dev-benchmark-tools tasks 18.1, 18.2; Req 19.5 to 19.8)."""
from __future__ import annotations

import os
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.commitment import CommitmentPaths, build_commitment, confirm, record_bytes
from annotation_autopsy.benchmark.gold.permit import GoldPermit, LockArgs, Withheld, permit_for_write
from annotation_autopsy.benchmark.gold.store import gold_key_problem, read_gold_key, write_gold_key
from annotation_autopsy.benchmark.lock import make_lock_record, verify_lock
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from tests.support.benchmark_cases import make_case, make_gold

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)


def _locked_round(out: Path, private: Path, gold_key_sha256: str = "d" * 64) -> LockArgs:
    out.mkdir(parents=True, exist_ok=True)
    private.mkdir(parents=True, exist_ok=True)
    (private / "authoring.json").write_text("a", encoding="utf-8")
    (private / "selection.json").write_text("s", encoding="utf-8")
    (out / "case_input.json").write_text("c", encoding="utf-8")
    (out / "answer_sheet.r1.csv").write_text("h", encoding="utf-8")
    paths = CommitmentPaths(out / "commitment_record.r1.json", out / "commitment_confirmation.r1.json", out / "answer_sheet.r1.csv",
                            out / "case_input.json", private / "authoring.json", private / "selection.json")
    paths.record.write_bytes(record_bytes(build_commitment(1, "dev", paths.authoring, paths.selection, paths.case_input,
                                                           paths.answer_sheet, 1, lambda: NOW, gold_key_sha256=gold_key_sha256)))
    paths.confirmation.write_bytes(record_bytes(confirm(paths.record, 1, "dev", sha256_file(paths.record), "c" * 40, "Owner", lambda: NOW)))
    answers = out / "labeller_answers.r1.csv"
    answers.write_text("x", encoding="utf-8")
    (out / "lock_record.r1.json").write_bytes(record_bytes(make_lock_record(1, answers, paths, lambda: NOW)))
    return LockArgs(out / "lock_record.r1.json", answers, paths, 1)


@given(segments=st.lists(st.sampled_from(["a", "b", ".", "..", "A"]), max_size=4), inside=st.booleans(), locked=st.booleans())
def test_the_gold_key_is_written_exactly_outside_or_with_a_verified_lock(tmp_path_factory: pytest.TempPathFactory, segments: list[str],
                                                                         inside: bool, locked: bool) -> None:
    base = tmp_path_factory.mktemp("gate")
    repo = base / "repo"
    (repo / "a" / "b").mkdir(parents=True)
    start = repo if inside else base / "elsewhere"
    start.mkdir(exist_ok=True)
    folder = start.joinpath(*segments) if segments else start
    lock = _locked_round(repo / "benchmark" / "dev", base / "private") if locked else None
    result = permit_for_write(folder, repo, lock)
    resolved_inside = os.path.normcase(str(folder.resolve())).startswith(os.path.normcase(str(repo.resolve())) + os.sep) or \
        os.path.normcase(str(folder.resolve())) == os.path.normcase(str(repo.resolve()))
    if not resolved_inside:
        assert isinstance(result, GoldPermit) and result.basis == "outside_repository"
    elif locked:
        assert isinstance(result, GoldPermit) and result.basis == "verified_lock"
    else:
        assert isinstance(result, Withheld)


def test_a_broken_lock_inside_the_repository_withholds(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    lock = _locked_round(repo / "out", tmp_path / "private")
    lock.commitment.authoring.write_text("changed", encoding="utf-8")
    assert isinstance(permit_for_write(repo / "out", repo, lock), Withheld)


def test_a_link_into_the_repository_counts_as_inside(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "inner").mkdir(parents=True)
    link = tmp_path / "link"
    try:
        link.symlink_to(repo / "inner", target_is_directory=True)
    except OSError:
        pytest.skip("symlink not permitted on this machine")
    assert isinstance(permit_for_write(link, repo, None), Withheld)


def test_a_resolution_error_counts_as_inside(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(self: Path, strict: bool = False) -> Path:
        raise OSError("no")

    monkeypatch.setattr(Path, "resolve", broken)
    assert isinstance(permit_for_write(tmp_path / "x", tmp_path / "repo", None), Withheld)


def test_the_store_needs_a_genuine_permit_or_lock(tmp_path: Path) -> None:
    case = make_case(0)
    gold = [make_gold(case, 0)]
    path = tmp_path / "gold_key.json"
    with pytest.raises(TypeError):
        GoldPermit("outside_repository")
    with pytest.raises(TypeError):
        write_gold_key(path, gold, Withheld())  # type: ignore[arg-type]
    permit = permit_for_write(tmp_path / "outside", tmp_path / "repo", None)
    assert isinstance(permit, GoldPermit)
    write_gold_key(path, gold, permit)
    assert read_gold_key(path, permit) == gold
    with pytest.raises(TypeError):
        read_gold_key(path, object())  # type: ignore[arg-type]
    lock = _locked_round(tmp_path / "round", tmp_path / "private", sha256_file(path))
    verified = verify_lock(lock.lock_path, lock.answers, lock.commitment, 1)
    rebuilt = ((tmp_path / "round" / "case_input.json").read_bytes(), path.read_bytes())
    assert read_gold_key(path, verified) == gold and gold_key_problem(verified, path, tmp_path / "round" / "case_input.json", rebuilt) is None


def test_after_a_lock_only_the_committed_gold_key_is_read(tmp_path: Path) -> None:
    """The rebuild, the committed hash and the file must agree; each disagreement has its own name."""
    case = make_case(0)
    path = tmp_path / "gold_key.json"
    write_gold_key(path, [make_gold(case, 0)], permit_for_write(tmp_path / "outside", tmp_path / "repo", None))
    good = path.read_bytes()
    lock = _locked_round(tmp_path / "round", tmp_path / "private", sha256_file(path))
    verified = verify_lock(lock.lock_path, lock.answers, lock.commitment, 1)
    case_input = tmp_path / "round" / "case_input.json"
    rebuilt = (case_input.read_bytes(), good)
    assert gold_key_problem(verified, path, case_input, rebuilt) is None
    assert gold_key_problem(verified, path, case_input, None) == "author_files_do_not_build"
    assert gold_key_problem(verified, path, case_input, (b"other", good)) == "case_input_not_reproduced"
    assert gold_key_problem(verified, path, case_input, (case_input.read_bytes(), good + b" ")) == "committed_gold_hash_wrong"
    assert gold_key_problem(verified, tmp_path / "absent.json", case_input, rebuilt) == "gold_key_missing"
    path.write_bytes(good + b" ")
    assert gold_key_problem(verified, path, case_input, rebuilt) == "gold_key_stale"
    with pytest.raises(ValueError):
        read_gold_key(path, verified)
    with pytest.raises(TypeError):
        gold_key_problem(object(), path, case_input, rebuilt)  # type: ignore[arg-type]
