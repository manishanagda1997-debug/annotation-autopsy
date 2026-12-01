"""Property 30 and the report mode of the agreement checker (dev-benchmark-tools task 23.3; Req 21.7, 21.8, 23)."""
from __future__ import annotations

import io
import json
from datetime import datetime, timezone
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.benchmark.commands import check_agreement
from annotation_autopsy.benchmark.gold.schema import GoldKey
from annotation_autopsy.benchmark.review.agreement import (
    DisclosureRow,
    cohen_kappa,
    initial_disagreements,
    raw_agreement,
    rule_shares,
    statistic,
)
from annotation_autopsy.benchmark.review.answers import Answer
from annotation_autopsy.benchmark.tools.canonical import sha256_file
from annotation_autopsy.benchmark.tools.cli import run
from annotation_autopsy.benchmark.tools.output import Reporter
from annotation_autopsy.benchmark.vocab import CaseId, Outcome
from tests.support.benchmark_build import builder_argv, locked_round, ready_round
from tests.support.benchmark_fixture import GOLD_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401

NOW = datetime(2026, 12, 3, 8, 0, tzinfo=timezone.utc)
OUTCOMES = st.sampled_from(list(Outcome))
RULES = st.lists(st.sampled_from(["2.1", "2.2", "3.2(a)", "4.1"]), max_size=3, unique=True).map(tuple)


@st.composite
def two_lists(draw: st.DrawFn) -> tuple[list[Outcome], list[Outcome]]:
    n = draw(st.integers(1, 30))
    return draw(st.lists(OUTCOMES, min_size=n, max_size=n)), draw(st.lists(OUTCOMES, min_size=n, max_size=n))


@settings(max_examples=300, deadline=None)
@given(two_lists())
def test_property_30_raw_agreement_and_kappa(pair: tuple[list[Outcome], list[Outcome]]) -> None:
    a, b = pair
    raw = raw_agreement(a, b)
    assert 0 <= raw <= 1 and raw == raw_agreement(b, a) and raw_agreement(a, a) == 1
    kappa = cohen_kappa(a, b)
    assert kappa == cohen_kappa(b, a)
    if kappa is not None:
        assert -1 <= kappa <= 1
    same = cohen_kappa(a, a)
    assert (same is None) == (len(set(a)) == 1)
    if len(set(a)) > 1:
        assert same == 1


def test_kappa_is_undefined_when_expected_agreement_is_one() -> None:
    a = [Outcome.SUPPORTED] * 4
    assert cohen_kappa(a, a) is None and statistic(None) == "undefined"
    assert cohen_kappa([Outcome.SUPPORTED, Outcome.CONTRADICTED], [Outcome.CONTRADICTED, Outcome.SUPPORTED]) == -1
    assert statistic(Fraction(-1, 3)) == "-0.3333" and statistic(Fraction(0)) == "0.0000"


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(RULES, RULES), min_size=1, max_size=20))
def test_property_30_rule_shares(pairs: list[tuple[tuple[str, ...], tuple[str, ...]]]) -> None:
    expected, cited = [p[0] for p in pairs], [p[1] for p in pairs]
    same, covered = rule_shares(expected, cited)
    assert 0 <= same <= covered <= 1
    assert rule_shares(expected, expected) == (1, 1)


def _gold(case_id: str, outcome: Outcome) -> GoldKey:
    return GoldKey(case_id=case_id, split="dev", conversation_id="1", rater_id="2", qc_direction="missed_issue", scenario_family="f",
                   reasoning_pattern="P1", topic_class="t", reason_template="r", expected_outcome=outcome, expected_rules=("2.1",),
                   acceptable_rules=(), rationale="x")


@settings(max_examples=200, deadline=None)
@given(st.lists(st.tuples(OUTCOMES, OUTCOMES), min_size=1, max_size=12))
def test_property_31_disagreements_are_exactly_the_differing_cases(pairs: list[tuple[Outcome, Outcome]]) -> None:
    ids = ["".join(chr(97 + (i // 26 ** k) % 26) for k in range(12)) for i in range(len(pairs))]
    gold = [_gold(i, a) for i, (a, _) in zip(ids, pairs)]
    answers = {i: Answer(b, ()) for i, (_, b) in zip(ids, pairs)}
    found = initial_disagreements(gold, answers)
    assert {d.case_id for d in found} == {i for i, (a, b) in zip(ids, pairs) if a != b}
    assert all((d.author_outcome, d.labeller_outcome) == pairs[ids.index(d.case_id)] for d in found)
    assert "supported" not in repr(found) and "contradicted" not in repr(found)


def _report(f: BenchmarkFixture, files: dict[str, Path], out: Path, *extra: str, folder_arg: bool = False) -> int:
    where = ["--print", "--folder", str(out)] if folder_arg else ["--output-folder", str(out)]
    argv = ["report", "--round", "1", "--authoring-file", str(files["authoring"]), "--selection-file", str(files["selection"]),
            *builder_argv(files), *where, *extra]
    return run(lambda a: check_agreement.main(a, root=f.root, now=lambda: NOW, pins=f.pins, expected=f.expected), argv)


def test_report_writes_the_list_and_the_report(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                               capsys: pytest.CaptureFixture[str]) -> None:
    files, out = locked_round(benchmark_fixture, tmp_path, NOW, flip=1)
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out) == 0
    printed = capsys.readouterr()
    assert "author-labeller agreement on the outcome, 3 cases: raw 0.6667" in printed.out
    assert "1 initial disagreements" in printed.out and "author supported" not in printed.out and "author contradicted" not in printed.out
    assert GOLD_MARKER not in printed.out + printed.err
    listed = json.loads((out / "initial_disagreements.r1.json").read_text(encoding="utf-8"))
    assert len(listed["disagreements"]) == 1 and set(listed["disagreements"][0]) == {"case_id", "author_outcome", "labeller_outcome"}
    report = json.loads((out / "agreement_report.r1.json").read_text(encoding="utf-8"))
    assert report["wording"] == "author-labeller agreement" and "independent" not in json.dumps(report)
    assert report["lock_record_sha256"] == sha256_file(out / "lock_record.r1.json")
    assert report["commitment_record_sha256"] == sha256_file(out / "commitment_record.r1.json")
    assert all(set(row) == set(DisclosureRow._fields) for row in report["disclosure"]) and len(report["disclosure"]) == 3
    assert GOLD_MARKER not in json.dumps(report)
    before = (out / "agreement_report.r1.json").read_bytes()
    assert _report(benchmark_fixture, files, out) == 0
    assert (out / "agreement_report.r1.json").read_bytes() == before


def test_print_mode_writes_nothing_and_discloses_five_values(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                             capsys: pytest.CaptureFixture[str]) -> None:
    files, out = locked_round(benchmark_fixture, tmp_path, NOW, flip=2)
    tree = {p.name: p.read_bytes() for p in out.iterdir()}
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out, folder_arg=True) == 0
    printed = capsys.readouterr().out
    assert {p.name: p.read_bytes() for p in out.iterdir()} == tree
    disclosed = [line for line in printed.splitlines() if "; labeller " in line]
    assert len(disclosed) == 3 and GOLD_MARKER not in printed
    assert _report(benchmark_fixture, files, out, "--output-folder", str(out), folder_arg=True) == 2
    assert {p.name: p.read_bytes() for p in out.iterdir()} == tree


@pytest.mark.parametrize("change", ["no_lock", "answers_edited", "authoring_edited"])
def test_no_gold_key_is_read_before_a_verified_lock(benchmark_fixture: BenchmarkFixture, tmp_path: Path, change: str,  # noqa: F811
                                                    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    if change == "no_lock":
        files, out = ready_round(benchmark_fixture, tmp_path, NOW)
        (out / "labeller_answers.r1.csv").write_text("case_id,outcome,rules\n", encoding="utf-8")
        expected = "lock_missing"
    else:
        files, out = locked_round(benchmark_fixture, tmp_path, NOW)
        target = out / "labeller_answers.r1.csv" if change == "answers_edited" else files["authoring"]
        target.write_bytes(target.read_bytes() + b"\n")
        expected = "answers_differ" if change == "answers_edited" else "authoring_file_changed"

    def forbidden(*_: object) -> None:
        raise AssertionError("the gold key was read")
    monkeypatch.setattr(check_agreement, "read_gold_key", forbidden)
    names = {p.name for p in out.iterdir()}
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out) == 3
    printed = capsys.readouterr()
    assert f"lock refused, {expected}" in printed.err and printed.out == ""
    assert {p.name for p in out.iterdir()} == names


def test_the_initial_disagreement_list_is_never_rewritten(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                          capsys: pytest.CaptureFixture[str]) -> None:
    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    assert _report(benchmark_fixture, files, out) == 0
    path = out / "initial_disagreements.r1.json"
    path.write_bytes(path.read_bytes().replace(b'"round": 1', b'"round": 1 '))
    edited = path.read_bytes()
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out, "--overwrite") == 3
    assert "is never rewritten" in capsys.readouterr().err and path.read_bytes() == edited


def test_a_stale_gold_key_is_refused(benchmark_fixture: BenchmarkFixture, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:  # noqa: F811
    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    gold = json.loads((out / "gold_key.json").read_text(encoding="utf-8"))
    gold["cases"] = gold["cases"][1:]
    (out / "gold_key.json").write_text(json.dumps(gold), encoding="utf-8")
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out) == 3
    assert "gold key refused, gold_key_stale: gold_key.json" in capsys.readouterr().err
    assert not (out / "agreement_report.r1.json").exists()


def test_disclose_needs_a_verified_lock_and_well_formed_rows() -> None:
    row = DisclosureRow(CaseId("abcdefghijkl"), Outcome.SUPPORTED, ("2.1",), Outcome.CONTRADICTED, ())
    with pytest.raises(TypeError):
        Reporter(out=io.StringIO()).disclose(object(), [row])  # type: ignore[arg-type]


def test_disclose_prints_nothing_when_a_row_is_malformed(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    from annotation_autopsy.benchmark.commands.lock_answers import commitment_paths
    from annotation_autopsy.benchmark.lock import verify_lock
    from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder

    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    lock = verify_lock(out / "lock_record.r1.json", out / "labeller_answers.r1.csv",
                       commitment_paths(OutputFolder(out, False), 1, files["authoring"], files["selection"]), 1)
    good = DisclosureRow(CaseId("abcdefghijkl"), Outcome.SUPPORTED, ("2.1",), Outcome.CONTRADICTED, ())
    stream = io.StringIO()
    Reporter(out=stream).disclose(lock, [good])
    assert stream.getvalue() == "abcdefghijkl: author supported, rules 2.1; labeller contradicted, rules none\n"
    for bad in [(*good[:2], (GOLD_MARKER,), *good[3:]), ("abcdefghijkl", *good[1:]), (*good, "extra"), good[:4]]:
        stream = io.StringIO()
        with pytest.raises(TypeError):
            Reporter(out=stream).disclose(lock, [good, bad])
        assert stream.getvalue() == ""


def test_an_unsafe_report_destination_is_refused_before_anything_is_printed(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                                           capsys: pytest.CaptureFixture[str]) -> None:
    import os

    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    assert _report(benchmark_fixture, files, out) == 0
    elsewhere = tmp_path / "elsewhere.json"
    elsewhere.write_text("{}", encoding="utf-8")
    report = out / "agreement_report.r1.json"
    report.unlink()
    try:
        os.symlink(elsewhere, report)
    except (OSError, NotImplementedError):
        pytest.skip("symlink not permitted on this machine")
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out, "--overwrite") == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "agreement_report.r1.json already exists" in printed.err
    assert report.is_symlink() and elsewhere.read_text(encoding="utf-8") == "{}"


def test_a_linked_disagreement_list_is_refused_unread(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                      monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    import os

    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    try:
        os.symlink(outside, out / "initial_disagreements.r1.json")
    except (OSError, NotImplementedError):
        pytest.skip("symlink not permitted on this machine")
    real_read = Path.read_bytes

    def guarded(self: Path) -> bytes:
        assert self.name != "initial_disagreements.r1.json", "the linked list was read"
        return real_read(self)
    monkeypatch.setattr(Path, "read_bytes", guarded)
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out) == 2
    printed = capsys.readouterr()
    assert printed.out == "" and "initial_disagreements.r1.json already exists" in printed.err
    assert not (out / "agreement_report.r1.json").exists()


@pytest.mark.parametrize("name", ["agreement_report.r1.json", "initial_disagreements.r1.json"])
def test_a_folder_at_an_output_name_is_refused_before_anything_is_printed(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                                         name: str, capsys: pytest.CaptureFixture[str]) -> None:
    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    (out / name).mkdir()
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out, "--overwrite") == 2
    printed = capsys.readouterr()
    assert printed.out == "" and f"{name} already exists" in printed.err and (out / name).is_dir()


def test_a_gold_key_edited_together_with_its_report_is_refused(benchmark_fixture: BenchmarkFixture, tmp_path: Path,  # noqa: F811
                                                                monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    """Not a rebuild: the gold key changes and only the build report's generated hash is rewritten to match. The
    commitment record still holds the committed hash, so the gold key is refused and never read."""
    files, out = locked_round(benchmark_fixture, tmp_path, NOW)
    gold = json.loads((out / "gold_key.json").read_text(encoding="utf-8"))
    gold["cases"][0]["rationale"] = "changed after the commitment"
    (out / "gold_key.json").write_text(json.dumps(gold), encoding="utf-8")
    report = json.loads((out / "build_report.json").read_text(encoding="utf-8"))
    report["generated_gold_key_sha256"] = sha256_file(out / "gold_key.json")
    (out / "build_report.json").write_text(json.dumps(report), encoding="utf-8")

    def forbidden(*_: object) -> None:
        raise AssertionError("the gold key was read")
    monkeypatch.setattr(check_agreement, "read_gold_key", forbidden)
    capsys.readouterr()
    assert _report(benchmark_fixture, files, out) == 3
    printed = capsys.readouterr()
    assert printed.out == "" and "gold key refused, gold_key_stale: gold_key.json" in printed.err
