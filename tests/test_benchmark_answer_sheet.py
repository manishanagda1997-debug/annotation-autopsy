"""Properties 29, 37 (same-run part), 40 (round parts) and 41 (dev-benchmark-tools task 20.3; Req 22, 28)."""
from __future__ import annotations

import csv
import io
import json
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES
from annotation_autopsy.benchmark.commands import confirm_commitment, make_answer_sheet
from annotation_autopsy.benchmark.commitment import CommitmentRecord
from annotation_autopsy.benchmark.review.answer_sheet import SHEET_COLUMNS
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from tests.support.benchmark_build import build, build_argv, make_inputs
from tests.support.benchmark_fixture import DEMOGRAPHIC_MARKER, GOLD_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401

NOW = datetime(2026, 12, 2, 9, 30, tzinfo=timezone.utc)


@pytest.fixture
def built(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> tuple[dict[str, Path], Path]:  # noqa: F811
    files = make_inputs(benchmark_fixture, tmp_path / "private", tmp_path / "work")
    out = tmp_path / "out"
    assert build(benchmark_fixture, build_argv(files, out)) == 0
    return files, out


def _sheet(f: BenchmarkFixture, files: dict[str, Path], out: Path, round_number: int = 1, *extra: str) -> int:
    argv = ["--round", str(round_number), "--split", "dev", "--authoring-file", str(files["authoring"]), "--selection-file",
            str(files["selection"]), "--labeller-name", "Manisha Nagda", "--labelled-on", "2026-12-02", "--output-folder", str(out), *extra]
    return run(lambda a: make_answer_sheet.main(a, root=f.root, now=lambda: NOW), argv)


def _files(out: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in sorted(out.iterdir())}


def test_the_sheet_has_one_row_per_case_and_empty_answer_columns(benchmark_fixture: BenchmarkFixture, built) -> None:  # noqa: ANN001, F811
    files, out = built
    assert _sheet(benchmark_fixture, files, out) == 0
    rows = list(csv.DictReader(io.StringIO((out / "answer_sheet.r1.csv").read_text(encoding="utf-8"))))
    cases = {c["case_id"]: c for c in json.loads((out / "case_input.json").read_text(encoding="utf-8"))["cases"]}
    assert tuple(rows[0]) == SHEET_COLUMNS and not set(SHEET_COLUMNS) & set(HIDDEN_FIELD_NAMES)
    assert [r["case_id"] for r in rows] == sorted(cases)
    for row in rows:
        case = cases[row["case_id"]]
        assert row["outcome"] == "" and row["rules"] == "" and row["labeller_name"] == "Manisha Nagda"
        assert (row["qc_reason"], row["bot_response"], row["disputed_field"]) == (case["qc_reason"], case["bot_response"], case["disputed_field"])
        assert json.loads(row["annotation"]) == case["annotation"]
    sheet = (out / "answer_sheet.r1.csv").read_text(encoding="utf-8")
    assert GOLD_MARKER not in sheet and DEMOGRAPHIC_MARKER not in sheet
    instructions = (out / "answer_sheet_instructions.md").read_text(encoding="utf-8")
    assert "insufficient_evidence" in instructions and "demo_safety_guideline_v1.md" in instructions


def test_the_sheet_and_the_record_are_written_together(benchmark_fixture: BenchmarkFixture, built) -> None:  # noqa: ANN001, F811
    files, out = built
    assert _sheet(benchmark_fixture, files, out) == 0
    record = CommitmentRecord.model_validate_json((out / "commitment_record.r1.json").read_text(encoding="utf-8"))
    assert record.answer_sheet_sha256 == sha256_file(out / "answer_sheet.r1.csv")
    assert record.case_input_sha256 == sha256_file(out / "case_input.json")
    assert record.authoring_file_sha256 == sha256_file(files["authoring"]) and record.case_count == 3
    assert GOLD_MARKER not in (out / "commitment_record.r1.json").read_text(encoding="utf-8")


@pytest.mark.parametrize("flags", [[], ["--overwrite"]])
def test_an_existing_round_is_never_replaced(benchmark_fixture: BenchmarkFixture, built, flags: list[str],  # noqa: ANN001, F811
                                             capsys: pytest.CaptureFixture[str]) -> None:
    files, out = built
    assert _sheet(benchmark_fixture, files, out) == 0
    before = _files(out)
    assert _sheet(benchmark_fixture, files, out, 1, *flags) == 3
    assert "round_exists" in capsys.readouterr().err and _files(out) == before


def test_the_next_round_leaves_round_1_unchanged(benchmark_fixture: BenchmarkFixture, built) -> None:  # noqa: ANN001, F811
    files, out = built
    assert _sheet(benchmark_fixture, files, out) == 0
    round_one = {k: v for k, v in _files(out).items() if ".r1." in k}
    assert _sheet(benchmark_fixture, files, out, 2) == 0
    assert {k: v for k, v in _files(out).items() if ".r1." in k} == round_one
    rows = list(csv.DictReader(io.StringIO((out / "answer_sheet.r2.csv").read_text(encoding="utf-8"))))
    assert len(rows) == 3 and all(r["outcome"] == "" for r in rows)


@pytest.mark.parametrize("which", ["authoring", "selection"])
def test_a_stale_build_writes_nothing(benchmark_fixture: BenchmarkFixture, built, which: str, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: ANN001, F811
    files, out = built
    files[which].write_bytes(files[which].read_bytes() + b" ")
    before = _files(out)
    assert _sheet(benchmark_fixture, files, out) == 3
    assert "build_stale" in capsys.readouterr().err and _files(out) == before


# ---------------------------------------------------------------- confirm_commitment


def _confirm(out: Path, digest: str, commit_id: str = "d" * 40, name: str = "Manisha Nagda") -> int:
    argv = ["--round", "1", "--pushed-record-sha256", digest, "--pushed-commit-id", commit_id, "--confirmed-by", name, "--output-folder", str(out)]
    return run(lambda a: confirm_commitment.main(a, now=lambda: NOW), argv)


def test_the_confirmation_is_written_only_for_matching_values(benchmark_fixture: BenchmarkFixture, built,  # noqa: ANN001, F811
                                                              capsys: pytest.CaptureFixture[str]) -> None:
    files, out = built
    assert _sheet(benchmark_fixture, files, out) == 0
    digest = sha256_file(out / "commitment_record.r1.json")
    assert _confirm(out, "0" * 64) == 3 and _confirm(out, digest, commit_id="xyz") == 3 and _confirm(out, digest, name=" ") == 3
    assert "confirmation_mismatch" in capsys.readouterr().err and not (out / "commitment_confirmation.r1.json").exists()
    assert _confirm(out, digest) == 0
    confirmation = json.loads((out / "commitment_confirmation.r1.json").read_text(encoding="utf-8"))
    assert confirmation["commitment_record_sha256"] == digest and confirmation["split"] == "dev"
