"""Property 28: the lock step and its verification (dev-benchmark-tools task 22.2; Req 20, 22.8, 23.1 to 23.3)."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.commands import lock_answers
from annotation_autopsy.benchmark.commands.lock_answers import commitment_paths
from annotation_autopsy.benchmark.commitment import LockRefused
from annotation_autopsy.benchmark.lock import LockRecord, verify_lock
from annotation_autopsy.benchmark.review.answers import parse_answers
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from tests.support.benchmark_build import answer_sheet, ready_round
from tests.support.benchmark_fixture import GOLD_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401

NOW = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc)


def _lock(f: BenchmarkFixture, files: dict[str, Path], out: Path) -> int:
    argv = ["--round", "1", "--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"]), "--output-folder", str(out)]
    return run(lambda a: lock_answers.main(a, root=f.root, now=lambda: NOW), argv)


@pytest.fixture
def round_one(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> tuple[dict[str, Path], Path]:  # noqa: F811
    return ready_round(benchmark_fixture, tmp_path, NOW)


def test_complete_answers_lock_with_the_four_hashes(benchmark_fixture: BenchmarkFixture, round_one) -> None:  # noqa: ANN001, F811
    files, out = round_one
    answers = answer_sheet(out)
    assert _lock(benchmark_fixture, files, out) == 0
    record = LockRecord.model_validate_json((out / "lock_record.r1.json").read_text(encoding="utf-8"))
    assert record.labeller_answers_sha256 == sha256_file(answers) and record.case_input_sha256 == sha256_file(out / "case_input.json")
    assert record.commitment_record_sha256 == sha256_file(out / "commitment_record.r1.json")
    assert record.commitment_confirmation_sha256 == sha256_file(out / "commitment_confirmation.r1.json")
    paths = commitment_paths(OutputFolder(out, False), 1, files["authoring"], files["selection"])
    assert verify_lock(out / "lock_record.r1.json", answers, paths, 1).round == 1
    assert not (out / "gold_key.json").exists() or GOLD_MARKER in (out / "gold_key.json").read_text(encoding="utf-8")


@pytest.mark.parametrize(("change", "check"), [("blank", "blank_outcome"), ("invalid", "invalid_outcome"), ("rule", "unknown_rule"),
                                               ("drop", "missing_case"), ("repeat", "case_repeated")])
def test_bad_answers_list_the_cases_and_write_nothing(benchmark_fixture: BenchmarkFixture, round_one, change: str, check: str,  # noqa: ANN001, F811
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    files, out = round_one
    path = answer_sheet(out)
    rows = list(csv.DictReader(io.StringIO(path.read_text(encoding="utf-8"))))
    if change == "blank":
        rows[0]["outcome"] = " "
    elif change == "invalid":
        rows[0]["outcome"] = "maybe"
    elif change == "rule":
        rows[0]["rules"] = "2.1, 9.9"
    elif change == "drop":
        rows.pop(0)
    else:
        rows.append(dict(rows[0]))
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=list(rows[0]), lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    path.write_text(buffer.getvalue(), encoding="utf-8")
    assert _lock(benchmark_fixture, files, out) == 1
    assert f": {check}" in capsys.readouterr().err
    assert not (out / "lock_record.r1.json").exists()


def test_an_existing_lock_record_is_never_replaced(benchmark_fixture: BenchmarkFixture, round_one, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: ANN001, F811
    files, out = round_one
    answer_sheet(out)
    assert _lock(benchmark_fixture, files, out) == 0
    before = (out / "lock_record.r1.json").read_bytes()
    assert _lock(benchmark_fixture, files, out) == 3
    assert "is never replaced" in capsys.readouterr().err and (out / "lock_record.r1.json").read_bytes() == before


@pytest.mark.parametrize("reason", ["authoring_file_changed", "confirmation_missing", "answer_sheet_changed"])
def test_the_chain_is_checked_before_the_answers(benchmark_fixture: BenchmarkFixture, round_one, reason: str,  # noqa: ANN001, F811
                                                 capsys: pytest.CaptureFixture[str]) -> None:
    files, out = round_one
    answer_sheet(out)
    {"authoring_file_changed": lambda: files["authoring"].write_text("{}", encoding="utf-8"),
     "confirmation_missing": lambda: (out / "commitment_confirmation.r1.json").unlink(),
     "answer_sheet_changed": lambda: (out / "answer_sheet.r1.csv").write_text("x", encoding="utf-8")}[reason]()
    assert _lock(benchmark_fixture, files, out) == 3
    assert f"lock refused, {reason}" in capsys.readouterr().err and not (out / "lock_record.r1.json").exists()


@pytest.mark.parametrize("reason", ["answers_differ", "lock_missing", "lock_unreadable", "case_input_differ"])
def test_verification_names_each_failing_file(benchmark_fixture: BenchmarkFixture, round_one, reason: str) -> None:  # noqa: ANN001, F811
    files, out = round_one
    answers = answer_sheet(out)
    assert _lock(benchmark_fixture, files, out) == 0
    paths = commitment_paths(OutputFolder(out, False), 1, files["authoring"], files["selection"])
    if reason == "answers_differ":
        answers.write_text(answers.read_text(encoding="utf-8").replace("supported", "contradicted", 1), encoding="utf-8")
    elif reason == "lock_missing":
        (out / "lock_record.r1.json").unlink()
    elif reason == "lock_unreadable":
        (out / "lock_record.r1.json").write_text(json.dumps({"round": 1}), encoding="utf-8")
    else:
        (out / "case_input.json").write_text("{}", encoding="utf-8")
    with pytest.raises(LockRefused) as refusal:
        verify_lock(out / "lock_record.r1.json", answers, paths, 1)
    expected = "case_input_differ" if reason == "case_input_differ" else reason
    assert str(refusal.value.reason) == expected


def test_parse_answers_accepts_rule_lists_in_several_spellings() -> None:
    data = b"case_id,outcome,rules\nabcdefghijkl,supported,\"2.1, 3.2(a)\"\nbcdefghijklm,insufficient_evidence,\n"
    answers, problems = parse_answers(data, ["abcdefghijkl", "bcdefghijklm"], frozenset({"2.1", "3.2(a)"}))
    assert problems == [] and answers["abcdefghijkl"].rules == ("2.1", "3.2(a)") and answers["bcdefghijklm"].rules == ()
