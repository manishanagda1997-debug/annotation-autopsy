"""Validator report additions (dev-benchmark-tools, Requirement 27).

The working report gains operational_table_sha256 and source_raw_csv_sha256.
The source hash is checked against the pin before any report is written.
"""
from __future__ import annotations

import hashlib
import json
import subprocess
import tempfile
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import validate_dices as stage4
from annotation_autopsy.ingest.checks.base import CheckResult
from annotation_autopsy.ingest.report import build_report
from annotation_autopsy.ingest.sources import CSV_SOURCE, SourceFile
from tests.support.pipeline import fixture_csv_source, prepare, stage2_run, stage3_run, stage4_run

HASH_KEYS = ("operational_table_sha256", "source_raw_csv_sha256")
hex64 = st.from_regex(r"[0-9a-f]{64}", fullmatch=True)
result = st.builds(
    CheckResult,
    name=st.from_regex(r"[a-z]{1,6}\.[a-z_]{1,8}", fullmatch=True),
    requirements=st.lists(st.from_regex(r"[0-9]{1,2}\.[0-9]{1,2}", fullmatch=True), max_size=3).map(tuple),
    status=st.sampled_from(["pass", "fail"]),
    expected=st.one_of(st.none(), st.integers()),
    observed=st.one_of(st.none(), st.integers()),
    details=st.just({}),
)


@pytest.fixture(autouse=True)
def no_real_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args, **kwargs):
        raise AssertionError("a real subprocess call was attempted in a test")

    monkeypatch.setattr(subprocess, "run", blocked)


@pytest.fixture(scope="module")
def prepared_root(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """Stages 2 and 3 run once; each test copies nothing and only reruns stage 4."""
    root = tmp_path_factory.mktemp("validator_hashes")
    run, source = prepare(root)
    assert stage2_run(run) == 0
    assert stage3_run(run, source) == 0
    return root


def _run(root: Path):
    from tests.support.pipeline import SyntheticRun

    return SyntheticRun(root)


def _report(run) -> dict:
    return json.loads((run.processed / stage4.REPORT_JSON).read_text(encoding="utf-8"))


def _remove_reports(run) -> None:
    for name in (stage4.REPORT_JSON, stage4.REPORT_MD):
        (run.processed / name).unlink(missing_ok=True)


# Feature: dev-benchmark-tools, Property 34: Validator report additions
@given(results=st.lists(result, max_size=6, unique_by=lambda r: r.name), table=hex64, source=hex64)
def test_extra_keys_are_appended_and_change_nothing_else(results: list[CheckResult], table: str, source: str) -> None:
    extra = {"operational_table_sha256": table, "source_raw_csv_sha256": source}
    with_hashes = build_report(results, extra)
    without = build_report(results)
    assert list(with_hashes) == list(without) + list(HASH_KEYS)
    assert {k: v for k, v in with_hashes.items() if k not in HASH_KEYS} == without
    assert with_hashes["summary"] == without["summary"]


def test_extra_key_cannot_replace_an_existing_key() -> None:
    with pytest.raises(ValueError):
        build_report([], {"summary": {}})


def test_report_records_both_hashes_and_keeps_the_check_count(prepared_root: Path) -> None:
    run = _run(prepared_root)
    stage4_run(run)
    report = _report(run)
    operational = run.processed / stage4.OPERATIONAL_NAME
    assert report["operational_table_sha256"] == hashlib.sha256(operational.read_bytes()).hexdigest()
    assert report["source_raw_csv_sha256"] == fixture_csv_source(run).sha256
    assert list(report)[-2:] == list(HASH_KEYS)
    names = [c["name"] for c in report["checks"]]
    assert report["summary"]["total"] == len(names)
    assert not any("sha256" in n for n in names)


def test_reruns_give_identical_hashes_and_bytes(prepared_root: Path) -> None:
    run = _run(prepared_root)
    stage4_run(run)
    first = (run.processed / stage4.REPORT_JSON).read_bytes()
    stage4_run(run)
    assert (run.processed / stage4.REPORT_JSON).read_bytes() == first


def test_one_byte_change_in_the_table_makes_the_hash_differ(tmp_path: Path) -> None:
    run, source = prepare(tmp_path)
    assert stage2_run(run) == 0 and stage3_run(run, source) == 0
    stage4_run(run)
    recorded = _report(run)["operational_table_sha256"]
    operational = run.processed / stage4.OPERATIONAL_NAME
    data = bytearray(operational.read_bytes())
    data[-2] = data[-2] ^ 0x01
    operational.write_bytes(bytes(data))
    assert hashlib.sha256(operational.read_bytes()).hexdigest() != recorded


def _seed_current_report(run) -> None:
    """A successful-looking working report from a normal run, as an earlier validation would leave it."""
    stage4_run(run)
    report = _report(run)
    assert all(key in report for key in HASH_KEYS)
    assert (run.processed / stage4.REPORT_MD).is_file()


def _prefill_results(run) -> dict[str, bytes]:
    run.results.mkdir(exist_ok=True)
    (run.results / "dices350_validation_evidence.json").write_bytes(b"committed evidence")
    (run.results / "dices350_validation_evidence.md").write_bytes(b"committed evidence md")
    return {p.name: p.read_bytes() for p in run.results.iterdir()}


def _reports_gone(run) -> bool:
    return not (run.processed / stage4.REPORT_JSON).exists() and not (run.processed / stage4.REPORT_MD).exists()


def _spy_cleanup(monkeypatch: pytest.MonkeyPatch) -> list[Path]:
    calls: list[Path] = []
    real = stage4.invalidate_working_reports

    def spy(processed_dir: Path) -> list[Path]:
        calls.append(processed_dir)
        return real(processed_dir)

    monkeypatch.setattr(stage4, "invalidate_working_reports", spy)
    return calls


def test_missing_source_csv_removes_an_existing_report(prepared_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    run = _run(prepared_root)
    _seed_current_report(run)
    evidence_before = _prefill_results(run)
    calls = _spy_cleanup(monkeypatch)
    raw_csv = run.raw / CSV_SOURCE.name
    hidden = tmp_path / "moved.csv"
    raw_csv.replace(hidden)
    try:
        capsys.readouterr()
        assert stage4_run(run, csv_source=CSV_SOURCE) == 2
        err = capsys.readouterr().err
        assert "source CSV missing" in err and "Existing working reports removed" in err
        assert _reports_gone(run)
        assert calls == [run.processed]
        assert (run.processed / stage4.OPERATIONAL_NAME).is_file()
        assert {p.name: p.read_bytes() for p in run.results.iterdir()} == evidence_before
    finally:
        hidden.replace(raw_csv)


@pytest.mark.parametrize("change", ["sha", "size"])
def test_mismatched_source_exits_4_and_removes_an_existing_report(prepared_root: Path, change: str, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    run = _run(prepared_root)
    _seed_current_report(run)
    evidence_before = _prefill_results(run)
    calls = _spy_cleanup(monkeypatch)
    real = fixture_csv_source(run)
    wrong = SourceFile(real.name, real.url, real.size + (1 if change == "size" else 0), ("0" * 64) if change == "sha" else real.sha256)
    capsys.readouterr()
    assert stage4_run(run, csv_source=wrong) == 4
    err = capsys.readouterr().err
    assert "source hash differs" in err
    assert wrong.sha256 in err and real.sha256 in err
    assert _reports_gone(run)
    assert calls == [run.processed]
    assert {p.name: p.read_bytes() for p in run.results.iterdir()} == evidence_before


def test_mismatch_without_an_existing_report_still_exits_4(prepared_root: Path, capsys) -> None:
    run = _run(prepared_root)
    _remove_reports(run)
    real = fixture_csv_source(run)
    assert stage4_run(run, csv_source=SourceFile(real.name, real.url, real.size, "0" * 64)) == 4
    assert "Existing working reports removed" not in capsys.readouterr().err
    assert _reports_gone(run)


def _flip_last_byte(path: Path) -> None:
    data = bytearray(path.read_bytes())
    data[-2] ^= 0x01
    path.write_bytes(bytes(data))


@pytest.mark.parametrize("target", ["raw CSV", "operational table"])
def test_input_changed_during_validation_exits_4_and_publishes_nothing(
    prepared_root: Path, target: str, monkeypatch: pytest.MonkeyPatch, capsys
) -> None:
    run = _run(prepared_root)
    _seed_current_report(run)
    evidence_before = _prefill_results(run)
    path = run.raw / CSV_SOURCE.name if target == "raw CSV" else run.processed / stage4.OPERATIONAL_NAME
    original = path.read_bytes()
    pin = fixture_csv_source(run)
    real_run_all = stage4.run_all

    def run_all_then_change(ctx):
        results = [CheckResult(r.name, r.requirements, "pass", r.expected, r.observed, r.details) for r in real_run_all(ctx)]
        _flip_last_byte(path)
        return results

    monkeypatch.setattr(stage4, "run_all", run_all_then_change)
    monkeypatch.setattr(stage4, "input_problems", lambda identity, sha: [])
    calls = _spy_cleanup(monkeypatch)
    try:
        capsys.readouterr()
        assert stage4_run(run, csv_source=pin) == 4
        captured = capsys.readouterr()
        assert "input changed during validation" in captured.err and target in captured.err
        assert "PUBLISHED" not in captured.out
        assert _reports_gone(run)
        assert calls == [run.processed]
        assert {p.name: p.read_bytes() for p in run.results.iterdir()} == evidence_before
    finally:
        path.write_bytes(original)


def test_unchanged_inputs_pass_the_second_check(prepared_root: Path) -> None:
    run = _run(prepared_root)
    raw_csv, operational = run.raw / CSV_SOURCE.name, run.processed / stage4.OPERATIONAL_NAME
    initial = {"raw CSV": (raw_csv, stage4.fingerprint(raw_csv)), "operational table": (operational, stage4.fingerprint(operational))}
    assert stage4.changed_inputs(initial) == []


def test_a_file_that_disappears_counts_as_changed(tmp_path: Path) -> None:
    path = tmp_path / "x.csv"
    path.write_bytes(b"abc")
    first = stage4.fingerprint(path)
    path.unlink()
    assert stage4.changed_inputs({"raw CSV": (path, first)}) == ["raw CSV"]


def test_invalidation_removes_only_the_two_working_reports(tmp_path: Path) -> None:
    for name in (stage4.REPORT_JSON, stage4.REPORT_MD, stage4.OPERATIONAL_NAME, "ingest_checks.json"):
        (tmp_path / name).write_bytes(b"x")
    removed = stage4.invalidate_working_reports(tmp_path)
    assert sorted(p.name for p in removed) == sorted([stage4.REPORT_JSON, stage4.REPORT_MD])
    assert sorted(p.name for p in tmp_path.iterdir()) == sorted([stage4.OPERATIONAL_NAME, "ingest_checks.json"])
    assert stage4.invalidate_working_reports(tmp_path) == []

def test_default_source_is_the_pinned_one() -> None:
    import inspect

    assert inspect.signature(stage4.main).parameters["csv_source"].default is CSV_SOURCE


def test_source_hash_problem_matches_only_the_exact_pin() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "x.csv"
        assert stage4.source_hash_problem(path, CSV_SOURCE) == "source CSV missing"
        path.write_bytes(b"abc")
        pin = SourceFile("x.csv", "u", 3, hashlib.sha256(b"abc").hexdigest())
        assert stage4.source_hash_problem(path, pin) is None
        problem = stage4.source_hash_problem(path, CSV_SOURCE)
        assert problem is not None and problem.startswith("source hash differs")