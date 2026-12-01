"""Properties 37 and 39, the commitment chain and the lock (dev-benchmark-tools task 17.3; Req 20, 28)."""
from __future__ import annotations

import ast
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark import commitment as commitment_module
from annotation_autopsy.benchmark.commitment import (
    CommitmentPaths,
    CommitmentRecord,
    LockRefused,
    build_commitment,
    confirm,
    record_bytes,
    verify_commitment,
)
from annotation_autopsy.benchmark.lock import VerifiedLock, make_lock_record, verify_lock
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from tests.support.benchmark_fixture import GOLD_MARKER

NOW = datetime(2026, 12, 2, 10, 0, tzinfo=timezone.utc)
COMMIT_ID = "a" * 40


def _round(tmp: Path) -> CommitmentPaths:
    private = tmp / "private"
    out = tmp / "out"
    private.mkdir()
    out.mkdir()
    (private / "authoring.json").write_text(f'{{"rationale": "{GOLD_MARKER}"}}', encoding="utf-8")
    (private / "selection.json").write_text(f'{{"skip_reason": "{GOLD_MARKER} skip"}}', encoding="utf-8")
    (out / "case_input.json").write_text('{"kind": "case_input", "cases": []}', encoding="utf-8")
    (out / "answer_sheet.r1.csv").write_text("case_id,outcome,rules\n", encoding="utf-8")
    return CommitmentPaths(record=out / "commitment_record.r1.json", confirmation=out / "commitment_confirmation.r1.json",
                           answer_sheet=out / "answer_sheet.r1.csv", case_input=out / "case_input.json",
                           authoring=private / "authoring.json", selection=private / "selection.json")


def _commit(paths: CommitmentPaths, now: datetime = NOW) -> CommitmentRecord:
    record = build_commitment(1, "dev", paths.authoring, paths.selection, paths.case_input, paths.answer_sheet, 20, lambda: now,
                              gold_key_sha256="d" * 64)
    paths.record.write_bytes(record_bytes(record))
    return record


def _confirm(paths: CommitmentPaths) -> None:
    confirmation = confirm(paths.record, 1, "dev", sha256_file(paths.record), COMMIT_ID, "Manisha Nagda", lambda: NOW)
    paths.confirmation.write_bytes(record_bytes(confirmation))


# ---------------------------------------------------------------- Property 37


def test_the_record_holds_exactly_the_schema_fields_and_the_four_hashes(tmp_path: Path) -> None:
    paths = _round(tmp_path)
    record = _commit(paths)
    data = json.loads(paths.record.read_text(encoding="utf-8"))
    assert set(data) == {"schema_version", "kind", "round", "split", "authoring_file_sha256", "selection_file_sha256", "case_input_sha256",
                         "answer_sheet_sha256", "gold_key_sha256", "case_count", "tool_version", "created_at_utc"}
    assert record.authoring_file_sha256 == sha256_file(paths.authoring) and record.selection_file_sha256 == sha256_file(paths.selection)
    assert record.case_input_sha256 == sha256_file(paths.case_input) and record.answer_sheet_sha256 == sha256_file(paths.answer_sheet)
    assert record.gold_key_sha256 == "d" * 64
    assert record.case_count == 20 and GOLD_MARKER not in paths.record.read_text(encoding="utf-8")


@given(minutes=st.integers(1, 10_000))
def test_same_inputs_same_bytes_and_the_clock_changes_only_the_time(tmp_path_factory: pytest.TempPathFactory, minutes: int) -> None:
    paths = _round(tmp_path_factory.mktemp("c"))
    first = record_bytes(build_commitment(1, "dev", paths.authoring, paths.selection, paths.case_input, paths.answer_sheet, 20, lambda: NOW,
                                          gold_key_sha256="d" * 64))
    again = record_bytes(build_commitment(1, "dev", paths.authoring, paths.selection, paths.case_input, paths.answer_sheet, 20, lambda: NOW,
                                          gold_key_sha256="d" * 64))
    later = build_commitment(1, "dev", paths.authoring, paths.selection, paths.case_input, paths.answer_sheet, 20,
                             lambda: NOW + timedelta(minutes=minutes), gold_key_sha256="d" * 64)
    assert first == again
    a, b = json.loads(first), later.model_dump(mode="json")
    assert {k for k in a if a[k] != b[k]} == {"created_at_utc"}


def test_a_clock_that_is_not_utc_is_refused(tmp_path: Path) -> None:
    paths = _round(tmp_path)
    with pytest.raises(ValueError):
        build_commitment(1, "dev", paths.authoring, paths.selection, paths.case_input, paths.answer_sheet, 1, lambda: datetime(2026, 1, 1),
                         gold_key_sha256="d" * 64)


def test_commitment_imports_only_vocab_and_tools_canonical() -> None:
    tree = ast.parse(Path(commitment_module.__file__).read_text(encoding="utf-8"))
    inner = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("annotation_autopsy")}
    assert inner == {"annotation_autopsy.benchmark.tools.canonical", "annotation_autopsy.benchmark.vocab"}


# ---------------------------------------------------------------- Property 39


@given(hash_ok=st.booleans(), commit_ok=st.booleans(), name=st.sampled_from(["Manisha Nagda", "", "  ", "two\nlines"]),
       round_ok=st.booleans(), split_ok=st.booleans())
def test_a_confirmation_is_written_exactly_when_every_value_holds(tmp_path_factory: pytest.TempPathFactory, hash_ok: bool, commit_ok: bool,
                                                                 name: str, round_ok: bool, split_ok: bool) -> None:
    paths = _round(tmp_path_factory.mktemp("k"))
    _commit(paths)
    digest = sha256_file(paths.record) if hash_ok else "0" * 64
    commit_id = COMMIT_ID if commit_ok else "A" * 40
    name_ok = bool(name.strip()) and "\n" not in name
    expected = hash_ok and commit_ok and name_ok and round_ok and split_ok
    try:
        confirm(paths.record, 1 if round_ok else 2, "dev" if split_ok else "heldout", digest, commit_id, name, lambda: NOW)
        written = True
    except LockRefused as refusal:
        written = False
        assert str(refusal.reason) == "confirmation_mismatch"
    assert written == expected


# ---------------------------------------------------------------- the chain and the lock


def _ready(tmp: Path) -> CommitmentPaths:
    paths = _round(tmp)
    _commit(paths)
    _confirm(paths)
    return paths


def test_the_unchanged_round_passes_and_locks(tmp_path: Path) -> None:
    paths = _ready(tmp_path)
    verify_commitment(paths, 1, "dev")
    answers = tmp_path / "out" / "labeller_answers.r1.csv"
    answers.write_text("case_id,outcome\n", encoding="utf-8")
    lock = make_lock_record(1, answers, paths, lambda: NOW)
    lock_path = tmp_path / "out" / "lock_record.r1.json"
    lock_path.write_bytes(record_bytes(lock))
    verified = verify_lock(lock_path, answers, paths, 1)
    assert isinstance(verified, VerifiedLock) and verified.commitment_record_sha256 == sha256_file(paths.record)


CHANGES = {
    "authoring_file_changed": lambda p: p.authoring.write_text("changed", encoding="utf-8"),
    "selection_file_changed": lambda p: p.selection.unlink(),
    "case_input_differ": lambda p: p.case_input.write_text("changed", encoding="utf-8"),
    "answer_sheet_changed": lambda p: p.answer_sheet.write_text("changed", encoding="utf-8"),
    "commitment_record_changed": lambda p: p.record.write_bytes(p.record.read_bytes() + b"\n"),
    "commitment_missing": lambda p: p.record.unlink(),
    "confirmation_missing": lambda p: p.confirmation.unlink(),
}


@pytest.mark.parametrize("reason", sorted(CHANGES))
def test_every_change_after_commitment_is_refused_by_name(tmp_path: Path, reason: str) -> None:
    paths = _ready(tmp_path)
    CHANGES[reason](paths)
    with pytest.raises(LockRefused) as refusal:
        verify_commitment(paths, 1, "dev")
    assert str(refusal.value.reason) == reason
    assert GOLD_MARKER not in str(refusal.value)


@pytest.mark.parametrize("change", ["answers", "lock", "missing_lock", "confirmation"])
def test_the_lock_refuses_a_changed_file(tmp_path: Path, change: str) -> None:
    paths = _ready(tmp_path)
    answers = tmp_path / "out" / "labeller_answers.r1.csv"
    answers.write_text("case_id,outcome\n", encoding="utf-8")
    lock_path = tmp_path / "out" / "lock_record.r1.json"
    lock_path.write_bytes(record_bytes(make_lock_record(1, answers, paths, lambda: NOW)))
    expected = {"answers": "answers_differ", "lock": "lock_unreadable", "missing_lock": "lock_missing", "confirmation": "confirmation_mismatch"}[change]
    if change == "answers":
        answers.write_text("case_id,outcome\nabcdefghijkl,supported\n", encoding="utf-8")
    elif change == "lock":
        lock_path.write_text("{}", encoding="utf-8")
    elif change == "missing_lock":
        lock_path.unlink()
    else:
        # a fresh confirmation with another commit id: the chain still holds, but the lock recorded the old one
        confirmation = confirm(paths.record, 1, "dev", sha256_file(paths.record), "b" * 40, "Manisha Nagda", lambda: NOW)
        paths.confirmation.write_bytes(record_bytes(confirmation))
    with pytest.raises(LockRefused) as refusal:
        verify_lock(lock_path, answers, paths, 1)
    assert str(refusal.value.reason) == expected


def test_a_verified_lock_cannot_be_built_by_hand() -> None:
    with pytest.raises(TypeError):
        VerifiedLock("a", "b", "c", 1)


def test_a_user_file_name_that_is_not_a_plain_label_is_not_echoed() -> None:
    assert str(LockRefused("authoring_file_changed", "my private notes.json").file) == "input_file"
