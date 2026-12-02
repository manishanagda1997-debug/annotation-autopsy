"""Property 32 (Sealer) and Property 38 (every single change after commitment is refused) (task 24.2; Req 25, 28.8, 28.9)."""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.commands import check_agreement, lock_answers, seal_split
from annotation_autopsy.benchmark.commands.lock_answers import commitment_paths
from annotation_autopsy.benchmark.gold.permit import GoldPermit, LockArgs, Withheld, permit_for_write
from annotation_autopsy.benchmark.review.seal import DEV_COUNTS, HEADER, parse_rows
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.vocab import Outcome, Split
from tests.support.benchmark_build import builder_argv, gold_answers, locked_round, ready_round, sealable_round
from tests.support.benchmark_fixture import GOLD_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401

NOW = datetime(2026, 12, 4, 8, 0, tzinfo=timezone.utc)


@pytest.fixture(scope="module")
def sealable_base(benchmark_fixture: BenchmarkFixture, tmp_path_factory: pytest.TempPathFactory) -> Path:  # noqa: F811
    base = tmp_path_factory.mktemp("sealable")
    sealable_round(benchmark_fixture, base, NOW)
    return base


@pytest.fixture
def sealable(sealable_base: Path, tmp_path: Path) -> tuple[dict[str, Path], Path, Path]:
    for name in ("private", "work", "out"):
        shutil.copytree(sealable_base / name, tmp_path / name)
    files = {"family": tmp_path / "work" / "families_dev.json", "candidates": tmp_path / "work" / "candidates.json",
             "selection": tmp_path / "private" / "selection.json", "authoring": tmp_path / "private" / "authoring.json",
             "used": tmp_path / "private" / "used.txt"}
    bench = tmp_path / "benchmark"
    bench.mkdir()
    return files, tmp_path / "out", bench


def _seal(f: BenchmarkFixture, files: dict[str, Path], out: Path, bench: Path, split: str = "dev") -> int:
    argv = ["--split", split, "--round", "1", "--work-folder", str(out), "--family-file", str(files["family"]), "--candidates-file",
            str(files["candidates"]), "--reserves-file", str(f.reserves_file), "--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"]),
            "--used-ids-file", str(files["used"]), "--seed", "9", "--output-folder", str(bench)]
    return run(lambda a: seal_split.main(a, root=f.root, pins=f.pins, expected=f.expected, now=lambda: NOW), argv)


def _verify(out: Path, bench: Path) -> int:
    return run(seal_split.main, ["--split", "dev", "--verify", "--folder", str(out), "--hashes-file", str(bench / "split_hashes.md")])


def _tree(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def test_dev_counts_are_five_per_outcome() -> None:
    assert dict(DEV_COUNTS) == {o: 5 for o in Outcome} and sum(DEV_COUNTS.values()) == 20


def test_a_sealable_split_is_sealed_once_and_verifies(benchmark_fixture: BenchmarkFixture, sealable,  # noqa: ANN001, F811
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    files, out, bench = sealable
    capsys.readouterr()
    assert _seal(benchmark_fixture, files, out, bench) == 0
    printed = capsys.readouterr()
    text = (bench / "split_hashes.md").read_text(encoding="utf-8")
    assert text.startswith(HEADER) and str(out) not in text and "/" not in text
    (row,) = parse_rows(text)
    assert (row.split.value, row.cases, row.date) == ("dev", 20, "2026-12-04")
    assert row.case_input_sha256 == sha256_file(out / "case_input.json") and row.gold_key_sha256 == sha256_file(out / "gold_key.json")
    assert "dev sealed with 20 cases" in printed.out and GOLD_MARKER not in printed.out + printed.err
    tree = _tree(out) | {f"b/{k}": v for k, v in _tree(bench).items()}
    assert _verify(out, bench) == 0
    assert _tree(out) | {f"b/{k}": v for k, v in _tree(bench).items()} == tree
    assert capsys.readouterr().out.count("matches the sealed hash: True") == 2
    before = (bench / "split_hashes.md").read_bytes()
    assert _seal(benchmark_fixture, files, out, bench) == 3
    assert "never replaced" in capsys.readouterr().err and (bench / "split_hashes.md").read_bytes() == before


@pytest.mark.parametrize("name", ["case_input.json", "gold_key.json"])
def test_a_one_byte_change_is_a_mismatch(benchmark_fixture: BenchmarkFixture, sealable, name: str,  # noqa: ANN001, F811
                                         capsys: pytest.CaptureFixture[str]) -> None:
    files, out, bench = sealable
    assert _seal(benchmark_fixture, files, out, bench) == 0
    data = bytearray((out / name).read_bytes())
    data[-2] ^= 1
    (out / name).write_bytes(bytes(data))
    capsys.readouterr()
    assert _verify(out, bench) == 1
    printed = capsys.readouterr().out
    assert f"{name} matches the sealed hash: False" in printed and printed.count(": True") == 1


def _edit_json(path: Path, change) -> None:  # noqa: ANN001
    value = json.loads(path.read_text(encoding="utf-8"))
    change(value)
    path.write_text(json.dumps(value), encoding="utf-8")


def _paired_edit(out: Path, change) -> None:  # noqa: ANN001
    """Not a rebuild: the gold key is edited and the build report's generated hash is rewritten to match it. The
    commitment record still holds the committed hash, so every check must refuse this gold key."""
    _edit_json(out / "gold_key.json", change)
    _edit_json(out / "build_report.json", lambda v: v.update(generated_gold_key_sha256=sha256_file(out / "gold_key.json")))


def _flagged(f: BenchmarkFixture) -> str:
    return str(json.loads(f.paths.cohort_file.read_text(encoding="utf-8"))["cohorts"]["removed_19"][0])


@pytest.mark.parametrize(("change", "check"), [
    ("unresolved", "disagreement_unresolved"), ("rewritten", "new_round_needed"), ("pool_missing", "pool_report_missing"),
    ("pool_failed", "pool_report_failed"), ("pool_stale", "pool_report_stale"), ("leak_failed", "leak_report_failed_or_stale"),
    ("lock_missing", "lock_missing"), ("answers", "answers_differ"), ("agreement_stale", "agreement_report_stale"),
    ("agreement_missing", "agreement_report_missing"), ("flagged", "gold_key_stale"), ("reused", "gold_key_stale"),
    ("counts", "gold_key_stale"), ("later_round", "later_round_exists"), ("invalidated", "round_invalidated"),
    ("split", "family_file_split_differs"), ("gold_stale", "gold_key_stale"), ("gold_paired_edit", "gold_key_stale"),
    ("disagreements_missing", "disagreements_missing"),
    ("round_three_only", "later_round_exists"), ("pool_duplicate_row", "pool_report_incomplete"),
    ("pool_malformed_row", "pool_report_incomplete"), ("pool_missing_family", "pool_report_incomplete"),
    ("pool_unhashable_value", "pool_report_incomplete"), ("pool_wrong_count", "pool_report_incomplete"),
    ("pool_candidates_missing", "pool_report_incomplete"), ("pool_candidates_text", "pool_report_incomplete"),
    ("pool_candidates_negative", "pool_report_incomplete"), ("pool_candidates_bool", "pool_report_incomplete"),
    ("pool_extra_field", "pool_report_incomplete")])
def test_every_single_failed_condition_is_listed_and_nothing_is_written(benchmark_fixture: BenchmarkFixture, sealable, change: str,  # noqa: ANN001, F811
                                                                       check: str, capsys: pytest.CaptureFixture[str]) -> None:
    files, out, bench = sealable
    log = out / "adjudication_entries.r1.jsonl"
    split = "dev"
    if change == "unresolved":
        log.write_bytes(log.read_bytes().splitlines(keepends=True)[0])
    elif change == "rewritten":
        log.write_bytes(log.read_bytes().replace(b"agreed_after_discussion", b"rewritten", 1))
    elif change == "pool_missing":
        (out / "pool_report.json").unlink()
    elif change == "pool_failed":
        _edit_json(out / "pool_report.json", lambda v: v.update(status="fail"))
    elif change == "pool_stale":
        _edit_json(out / "pool_report.json", lambda v: v.update(candidates_sha256="0" * 64))
    elif change == "leak_failed":
        _edit_json(out / "leak_check_report.json", lambda v: v.update(status="fail"))
    elif change == "lock_missing":
        (out / "lock_record.r1.json").unlink()
    elif change == "answers":
        gold_answers(out, flip=3)
    elif change == "agreement_stale":
        _edit_json(out / "agreement_report.r1.json", lambda v: v.update(lock_record_sha256="0" * 64))
    elif change == "agreement_missing":
        (out / "agreement_report.r1.json").unlink()
    elif change == "flagged":
        _paired_edit(out, lambda v: v["cases"][0].update(rater_id=_flagged(benchmark_fixture)))
    elif change == "reused":
        _paired_edit(out, lambda v: v["cases"][1].update(conversation_id=v["cases"][0]["conversation_id"]))
    elif change == "counts":
        _paired_edit(out, lambda v: v["cases"][0].update(
            expected_outcome="supported" if v["cases"][0]["expected_outcome"] != "supported" else "contradicted"))
    elif change == "later_round":
        (out / "answer_sheet.r2.csv").write_text("case_id,outcome,rules\n", encoding="utf-8")
    elif change == "invalidated":
        log.write_bytes(log.read_bytes() + b'{"entered_on": "2026-12-03", "kind": "round_invalidated", "reason": "edited"}\n')
    elif change == "split":
        split = "heldout"
    elif change == "gold_stale":
        _edit_json(out / "gold_key.json", lambda v: v["cases"][0].update(rationale="changed"))
    elif change == "gold_paired_edit":
        _paired_edit(out, lambda v: v["cases"][0].update(rationale="changed"))
    elif change == "round_three_only":
        (out / "commitment_record.r3.json").write_text("{}", encoding="utf-8")
    elif change == "pool_duplicate_row":
        _edit_json(out / "pool_report.json", lambda v: v["families"].append(dict(v["families"][0])))
    elif change == "pool_malformed_row":
        _edit_json(out / "pool_report.json", lambda v: v["families"].append("x"))
    elif change == "pool_missing_family":
        _edit_json(out / "pool_report.json", lambda v: v["families"].pop())
    elif change == "pool_unhashable_value":
        _edit_json(out / "pool_report.json", lambda v: v["families"][0].update(family_id=["a"], planned={"b": 1}))
    elif change == "pool_candidates_missing":
        _edit_json(out / "pool_report.json", lambda v: v["families"][0].pop("candidates"))
    elif change == "pool_candidates_text":
        _edit_json(out / "pool_report.json", lambda v: v["families"][0].update(candidates="12"))
    elif change == "pool_candidates_negative":
        _edit_json(out / "pool_report.json", lambda v: v["families"][0].update(candidates=-1))
    elif change == "pool_candidates_bool":
        _edit_json(out / "pool_report.json", lambda v: v["families"][0].update(candidates=True))
    elif change == "pool_extra_field":
        _edit_json(out / "pool_report.json", lambda v: v["families"][0].update(note="x"))
    elif change == "pool_wrong_count":
        _edit_json(out / "pool_report.json", lambda v: v["families"][0].update(planned=v["families"][0]["planned"] + 1))
    else:
        (out / "initial_disagreements.r1.json").unlink()
    capsys.readouterr()
    assert _seal(benchmark_fixture, files, out, bench, split) == 1
    err = capsys.readouterr().err
    assert f"seal check failed: {check}\n" in err and GOLD_MARKER not in err
    assert not (bench / "split_hashes.md").exists()


def test_only_later_rounds_count_as_later(tmp_path: Path) -> None:
    from annotation_autopsy.benchmark.tools.layout import round_of

    assert [round_of(n) for n in ("answer_sheet.r3.csv", "lock_record.r12.json", "case_input.json", "notes.r2.txt", "answer_sheet.r2.json")] \
        == [3, 12, None, None, None]


def _gold_rows(n: int = 20) -> list:  # noqa: ANN202
    from annotation_autopsy.benchmark.gold.schema import GoldKey
    outcomes = [o for o in Outcome for _ in range(5)]
    return [GoldKey(case_id="".join(chr(97 + (i // 26 ** k) % 26) for k in range(12)), split="dev", conversation_id=str(100 + i),
                    rater_id=str(500 + i), qc_direction="missed_issue", scenario_family="f", reasoning_pattern="P1", topic_class="t",
                    reason_template="r", expected_outcome=outcomes[i], expected_rules=(), acceptable_rules=(), rationale="x")
            for i in range(n)]


@pytest.mark.parametrize(("change", "check"), [("flagged", "flagged_rater_in_gold"), ("reused", "conversation_reused"),
                                               ("counts", "dev_counts_differ"), ("split", "gold_split_differs"), ("ids", "key_cases_differ")])
def test_the_gold_checks_name_each_problem(change: str, check: str) -> None:
    """The gold checks themselves, on gold keys built directly: a genuine build cannot produce these keys, and an
    edited gold key never reaches these checks after a lock (the commitment hash refuses it first)."""
    from annotation_autopsy.benchmark.review.seal import gold_failures
    from tests.support.benchmark_families import dev_file

    rows = _gold_rows()
    ids = [g.case_id for g in rows]
    assert gold_failures(rows, ids, dev_file(), Split.DEV, frozenset()) == []
    flagged: frozenset[str] = frozenset()
    if change == "flagged":
        flagged = frozenset({rows[3].rater_id})
    elif change == "reused":
        rows[1] = rows[1].model_copy(update={"conversation_id": rows[0].conversation_id})
    elif change == "counts":
        rows[0] = rows[0].model_copy(update={"expected_outcome": Outcome.CONTRADICTED})
    elif change == "split":
        rows[0] = rows[0].model_copy(update={"split": Split.HELDOUT})
    else:
        ids = ids[1:]
    assert check in gold_failures(rows, ids, dev_file(), Split.DEV, flagged)


def test_a_frozen_input_change_stops_the_sealer_first(benchmark_fixture: BenchmarkFixture, sealable, tmp_path: Path,  # noqa: ANN001, F811
                                                      capsys: pytest.CaptureFixture[str]) -> None:
    files, out, bench = sealable
    fixture = benchmark_fixture.copy_to(tmp_path / "copy")
    guideline = fixture.root / "data" / "demo_guideline" / "demo_safety_guideline_v1.md"
    guideline.write_bytes(guideline.read_bytes() + b"x")
    capsys.readouterr()
    assert _seal(fixture, files, out, bench) == 2
    assert "the frozen input changed" in capsys.readouterr().err and not (bench / "split_hashes.md").exists()


# ---------------------------------------------------------------- Property 38

def _append(path: Path, extra: bytes) -> None:
    path.write_bytes(path.read_bytes() + extra)


CHANGES = {
    "authoring_byte": ("authoring_file_changed", lambda files, out: _append(files["authoring"], b" ")),
    "selection_byte": ("selection_file_changed", lambda files, out: _append(files["selection"], b" ")),
    "case_input_byte": ("case_input_differ", lambda files, out: _append(out / "case_input.json", b" ")),
    "sheet_byte": ("answer_sheet_changed", lambda files, out: _append(out / "answer_sheet.r1.csv", b"\n")),
    "record_byte": ("commitment_record_changed", lambda files, out: _append(out / "commitment_record.r1.json", b" ")),
    "authoring_deleted": ("authoring_file_changed", lambda files, out: files["authoring"].unlink()),
    "record_deleted": ("commitment_missing", lambda files, out: (out / "commitment_record.r1.json").unlink()),
    "confirmation_deleted": ("confirmation_missing", lambda files, out: (out / "commitment_confirmation.r1.json").unlink()),
}


def _no_gold_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden(*_: object) -> None:
        raise AssertionError("the gold key was read after a refusal")
    monkeypatch.setattr(check_agreement, "read_gold_key", forbidden)
    monkeypatch.setattr(seal_split, "read_gold_key", forbidden)


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_property_38_the_lock_step_refuses_each_change(benchmark_fixture: BenchmarkFixture, tmp_path: Path, change: str,  # noqa: F811
                                                       capsys: pytest.CaptureFixture[str]) -> None:
    files, out = ready_round(benchmark_fixture, tmp_path, NOW)
    gold_answers(out)
    reason, apply = CHANGES[change]
    apply(files, out)
    capsys.readouterr()
    argv = ["--round", "1", "--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"]), "--output-folder", str(out)]
    assert run(lambda a: lock_answers.main(a, root=benchmark_fixture.root, now=lambda: NOW), argv) == 3
    assert f"lock refused, {reason}:" in capsys.readouterr().err and not (out / "lock_record.r1.json").exists()


@pytest.mark.parametrize("change", sorted(CHANGES))
def test_property_38_agreement_sealer_and_permit_refuse_each_change(benchmark_fixture: BenchmarkFixture, tmp_path: Path, change: str,  # noqa: F811
                                                                    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    reason, apply = CHANGES[change]
    paths = commitment_paths(OutputFolder(out, False), 1, files["authoring"], files["selection"])
    lock_args = LockArgs(out / "lock_record.r1.json", out / "labeller_answers.r1.csv", paths, 1)
    inside = benchmark_fixture.root / "benchmark"
    assert isinstance(permit_for_write(inside, benchmark_fixture.root, lock_args), GoldPermit)
    apply(files, out)
    _no_gold_reads(monkeypatch)
    authored = ["--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"])]
    capsys.readouterr()
    assert run(lambda a: check_agreement.main(a, root=benchmark_fixture.root, now=lambda: NOW, pins=benchmark_fixture.pins,
                                              expected=benchmark_fixture.expected),
               ["report", "--round", "1", *authored, *builder_argv(files), "--output-folder", str(out)]) == 3
    assert f"lock refused, {reason}:" in capsys.readouterr().err
    bench = tmp_path / "bench"
    bench.mkdir()
    assert _seal(benchmark_fixture, files, out, bench) == 1
    assert f"seal check failed: {reason}\n" in capsys.readouterr().err and not (bench / "split_hashes.md").exists()
    assert isinstance(permit_for_write(inside, benchmark_fixture.root, lock_args), Withheld)
