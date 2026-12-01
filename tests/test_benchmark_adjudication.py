"""Property 31 (adjudication entries) and Property 40 (invalidate-round) (dev-benchmark-tools task 23.3; Req 24, 28.10)."""
from __future__ import annotations

import json
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.benchmark.commands import check_agreement
from annotation_autopsy.benchmark.review import adjudication as log
from annotation_autopsy.benchmark.tools.cli import run
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.vocab import Decision
from tests.support.benchmark_build import builder_argv, locked_round
from tests.support.benchmark_fixture import BenchmarkFixture, benchmark_fixture  # noqa: F401

NOW = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc)
LOG = "adjudication_entries.r1.jsonl"
REASONS = st.text(alphabet=st.sampled_from(list("ab \t\n\r\x0b\x0c\x1c \u0085é")), max_size=8)


def _good(reason: str) -> bool:
    return bool(reason.strip()) and not any(c in reason for c in "\n\r\x0b\x0c\x1c\x1d\x1e  \u0085")


@settings(max_examples=400, deadline=None)
@given(REASONS, st.sampled_from([*[d.value for d in Decision], "unresolved", "agreed"]))
def test_property_31_an_entry_is_accepted_exactly_for_an_allowed_decision_and_a_one_line_reason(reason: str, decision: str) -> None:
    allowed = decision in {d.value for d in Decision}
    try:
        line = log.case_line("abcdefghijkl", Decision(decision), reason, "2026-12-03")
    except (log.EntryRefused, ValueError):
        assert not (allowed and _good(reason))
    else:
        assert allowed and _good(reason)
        assert line.endswith(b"\n") and line.count(b"\n") == 1
        assert log.read_log(line) == [log.CaseEntry("abcdefghijkl", Decision(decision), reason, "2026-12-03")]


@settings(max_examples=300, deadline=None)
@given(st.lists(st.text(alphabet="abc ", min_size=1, max_size=5).filter(str.strip), max_size=4), REASONS)
def test_property_40_round_invalidated_lines_leave_earlier_bytes_unchanged(earlier: list[str], reason: str) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        folder = OutputFolder(Path(tmp), overwrite=False)
        name = LayoutName.for_round("adjudication_entries", 1)
        for text in earlier:
            folder.append(name, log.case_line("abcdefghijkl", Decision.REPLACED, text, "2026-12-01"))
        before = folder.path_of(name).read_bytes() if earlier else b""
        try:
            line = log.invalidated_line(reason, "2026-12-03")
        except log.EntryRefused:
            assert not _good(reason)
            return
        assert _good(reason)
        folder.append(name, line)
        after = folder.path_of(name).read_bytes()
        assert after.startswith(before) and after[len(before):] == line
        assert json.loads(line) == {"kind": "round_invalidated", "reason": reason, "entered_on": "2026-12-03"}
        assert log.invalidated(log.read_log(after))


def _run(f: BenchmarkFixture, *argv: str) -> int:
    return run(lambda a: check_agreement.main(a, root=f.root, now=lambda: NOW, pins=f.pins, expected=f.expected), list(argv))


def _adjudicate(f: BenchmarkFixture, out: Path, case_id: str, decision: str = "agreed_after_discussion", reason: str = "author wording fixed") -> int:
    return _run(f, "adjudicate", "--round", "1", "--case-id", case_id, "--decision", decision, "--reason", reason, "--output-folder", str(out))


def _report(f: BenchmarkFixture, files: dict[str, Path], out: Path, *extra: str) -> int:
    return _run(f, "report", "--round", "1", "--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"]),
                *builder_argv(files), "--output-folder", str(out), *extra)


@pytest.fixture
def reported(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> tuple[dict[str, Path], Path, list[str]]:  # noqa: F811
    files, out = locked_round(benchmark_fixture, tmp_path, NOW, flip=2)
    assert _report(benchmark_fixture, files, out) == 0
    ids = [d["case_id"] for d in json.loads((out / "initial_disagreements.r1.json").read_text(encoding="utf-8"))["disagreements"]]
    return files, out, ids


def test_entries_need_the_disagreement_list_first(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                  capsys: pytest.CaptureFixture[str]) -> None:
    _, out = locked_round(benchmark_fixture, tmp_path, NOW)
    capsys.readouterr()
    assert _adjudicate(benchmark_fixture, out, "abcdefghijkl") == 2
    assert "entry refused (disagreements_missing)" in capsys.readouterr().err and not (out / LOG).exists()


def test_entries_are_appended_and_counted(benchmark_fixture: BenchmarkFixture, reported, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: ANN001, F811
    files, out, ids = reported
    assert len(ids) == 2
    assert _adjudicate(benchmark_fixture, out, ids[0], "rewritten", "the qc reason named the wrong turn") == 0
    first = (out / LOG).read_bytes()
    assert _adjudicate(benchmark_fixture, out, ids[1]) == 0
    assert (out / LOG).read_bytes().startswith(first)
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out) == 2
    assert "agreement_report.r1.json already exists" in capsys.readouterr().err
    assert _report(benchmark_fixture, files, out, "--overwrite") == 0
    assert "1 agreed after discussion, 1 rewritten, 0 replaced, 0 unresolved; a new round is needed before sealing: True" in capsys.readouterr().out
    report = json.loads((out / "agreement_report.r1.json").read_text(encoding="utf-8"))["adjudication"]
    assert report["rewritten"] == {"count": 1, "reasons": ["the qc reason named the wrong turn"]} and report["new_round_needed"] is True


@pytest.mark.parametrize(("case", "reason", "check"), [
    ("other", "fine", "not_a_disagreement"), ("bad id!", "fine", "not_a_disagreement"), ("first", "", "reason_not_one_line"),
    ("first", "   ", "reason_not_one_line"), ("first", "two\nlines", "reason_not_one_line"), ("first", "end\r", "reason_not_one_line"),
    ("again", "fine", "already_decided")])
def test_bad_entries_are_refused_and_nothing_is_written(benchmark_fixture: BenchmarkFixture, reported, case: str, reason: str,  # noqa: ANN001, F811
                                                        check: str, capsys: pytest.CaptureFixture[str]) -> None:
    _, out, ids = reported
    target = {"first": ids[0], "again": ids[0], "bad id!": "bad id!"}.get(case)
    if case == "other":
        all_ids = [c["case_id"] for c in json.loads((out / "gold_key.json").read_text(encoding="utf-8"))["cases"]]
        target = next(i for i in all_ids if i not in ids)
    if case == "again":
        assert _adjudicate(benchmark_fixture, out, ids[0]) == 0
    before = (out / LOG).read_bytes() if (out / LOG).exists() else None
    capsys.readouterr()
    assert _adjudicate(benchmark_fixture, out, target, reason=reason) == 2
    assert f"entry refused ({check})" in capsys.readouterr().err
    assert ((out / LOG).read_bytes() if (out / LOG).exists() else None) == before


def test_an_unknown_decision_is_a_usage_error(benchmark_fixture: BenchmarkFixture, reported) -> None:  # noqa: ANN001, F811
    _, out, ids = reported
    assert _adjudicate(benchmark_fixture, out, ids[0], decision="unresolved") == 2
    assert not (out / LOG).exists()


def test_invalidate_round_works_on_a_round_that_fails_verification(benchmark_fixture: BenchmarkFixture, reported,  # noqa: ANN001, F811
                                                                    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    files, out, ids = reported
    assert _adjudicate(benchmark_fixture, out, ids[0], "replaced", "the conversation turned out unusable") == 0
    earlier = (out / LOG).read_bytes()
    files["authoring"].write_bytes(files["authoring"].read_bytes() + b" ")
    (out / "commitment_confirmation.r1.json").unlink()

    def forbidden(*_: object) -> None:
        raise AssertionError("invalidate-round must verify nothing and read no gold key")
    monkeypatch.setattr(check_agreement, "read_gold_key", forbidden)
    monkeypatch.setattr(check_agreement, "verify_lock", forbidden)
    for bad in ("", "a\nb"):
        assert _run(benchmark_fixture, "invalidate-round", "--round", "1", "--reason", bad, "--output-folder", str(out)) == 2
    assert (out / LOG).read_bytes() == earlier
    assert _run(benchmark_fixture, "invalidate-round", "--round", "1", "--reason", "authoring file edited after the record",
                "--output-folder", str(out)) == 0
    after = (out / LOG).read_bytes()
    assert after.startswith(earlier)
    assert json.loads(after[len(earlier):]) == {"kind": "round_invalidated", "reason": "authoring file edited after the record",
                                                "entered_on": "2026-12-03"}
    capsys.readouterr()
    assert _adjudicate(benchmark_fixture, out, ids[1]) == 2
    assert "entry refused (round_invalidated)" in capsys.readouterr().err
    assert _report(benchmark_fixture, files, out) == 3
    assert "round 1 is logged as invalid" in capsys.readouterr().err and (out / LOG).read_bytes() == after


def test_tally_counts_unresolved_cases_and_ignores_entries_for_other_cases() -> None:
    lines = [log.CaseEntry("aaaaaaaaaaaa", Decision.AGREED_AFTER_DISCUSSION, "REASONMARK1", "d"),
             log.CaseEntry("zzzzzzzzzzzz", Decision.REPLACED, "REASONMARK2", "d")]
    tally = log.tally(["aaaaaaaaaaaa", "bbbbbbbbbbbb"], lines)
    assert (tally.agreed, tally.unresolved, tally.replaced, tally.new_round_needed) == (1, 1, (), False)
    assert "REASONMARK" not in repr(lines) + repr(tally)
