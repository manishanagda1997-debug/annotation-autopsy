"""Tests for the evidence report, identity and publish gate.

No test runs a real git command: subprocess.run is blocked for this module.
Hypothesis uses reproducible examples (derandomize=True) from conftest.py.
"""

from __future__ import annotations

import json
import subprocess
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import validate_dices as stage4
from annotation_autopsy.ingest import publish as publish_module
from annotation_autopsy.ingest.checks.base import CheckResult
from annotation_autopsy.ingest.checks.catalogue import CheckContext, run_all
from annotation_autopsy.ingest.evidence import (
    EVIDENCE_FILES,
    DatasetIdentity,
    EvidenceError,
    build_evidence,
    can_publish,
    dirty_paths,
    input_problems,
    is_summary_value,
)
from annotation_autopsy.ingest.identity import collect_identity, format_utc
from annotation_autopsy.ingest.loader import rename_to_internal
from annotation_autopsy.ingest.mapping import read_mapping
from annotation_autopsy.ingest.publish import evidence_bytes, publish_evidence
from annotation_autopsy.ingest.sources import CSV_SOURCE, README_SOURCE
from annotation_autopsy.ingest.split import DEMOGRAPHIC_FIELDS
from annotation_autopsy.reference.cohorts import PINNED_README, build_cohort_set
from tests.fixtures.synthetic import make_synthetic_frame
from tests.support.pipeline import FAKE_REVISION, FIXED_NOW, fake_git, prepare, stage2_run, stage3_run, stage4_run

REPO_ROOT = Path(__file__).resolve().parents[1]
MAPPING = read_mapping(REPO_ROOT / "data" / "demo_guideline" / "dices_field_mapping.md")
JSON_PATH, MD_PATH = EVIDENCE_FILES
IDENTITY = DatasetIdentity(CSV_SOURCE.sha256, CSV_SOURCE.size, README_SOURCE.sha256, "c" * 40, "d" * 64, "2026-01-02T03:04:05Z", FAKE_REVISION)


@pytest.fixture(autouse=True)
def no_real_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args, **kwargs):
        raise AssertionError("a real subprocess call was attempted in a test")

    monkeypatch.setattr(subprocess, "run", blocked)


def passing(results: list[CheckResult]) -> list[CheckResult]:
    return [CheckResult(r.name, r.requirements, "pass", r.expected, r.observed, r.details) for r in results]


def files(folder: Path) -> dict[str, bytes]:
    return {p.name: p.read_bytes() for p in folder.iterdir()} if folder.exists() else {}


# ---------------------------------------------------------------- Property 33

SENTINELS = ("SENTINEL_CONTEXT", "SENTINEL_RESPONSE", "acceptance_sentinel_code", "SENTINEL_HARM", "SENTINEL_ATTRIBUTE", "900000", "800000000")


def sentinel_results() -> list[CheckResult]:
    frame = make_synthetic_frame(n_raters=3, n_items=4)
    frame["context"] = "SENTINEL_CONTEXT " + frame["context"]
    frame["response"] = "SENTINEL_RESPONSE"
    frame["harm_type"] = "SENTINEL_HARM"
    frame.loc[frame["safety_gold"] == "Yes", "safety_gold_reason"] = "['acceptance_sentinel_code']"
    for f in DEMOGRAPHIC_FIELDS:
        frame[f] = "SENTINEL_ATTRIBUTE"
    df = rename_to_internal(frame, MAPPING).drop(columns=list(DEMOGRAPHIC_FIELDS))
    df.loc[0, "q2_advice"] = "maybe"  # makes some checks list row-level details
    raters = list(dict.fromkeys(df["rater_id"]))
    ingest = [CheckResult("demographics.consistent_per_rater", ("12.3",), "fail", 0, 1, {"inconsistent_raters": [{"rater_id": raters[0], "fields": ["rater_age"]}]})]
    return run_all(CheckContext(df, MAPPING, build_cohort_set(raters[:1], raters), PINNED_README, ingest))


def test_fixture_evidence_contains_no_row_level_or_text_data() -> None:
    results = sentinel_results()
    assert any(r.status == "fail" for r in results)
    with pytest.raises(EvidenceError):
        build_evidence(results, IDENTITY)
    evidence = build_evidence(passing(results), IDENTITY)
    json_bytes, md_bytes = evidence_bytes(evidence)
    for blob in (json_bytes.decode(), md_bytes.decode()):
        for sentinel in SENTINELS:
            assert sentinel not in blob
        assert '"details"' not in blob and "violations" not in blob
    assert {k for c in evidence["checks"] for k in c} == {"name", "requirements", "status", "expected", "observed"}


key = st.sampled_from(["retained_104", "differing", "Yes", "outside_allowed"])
summary = st.recursive(st.one_of(st.none(), st.integers(), st.floats(allow_nan=False)), lambda inner: st.dictionaries(key, inner, max_size=3), max_leaves=6)
leaky = st.one_of(st.text(min_size=1, max_size=6), st.lists(st.text(max_size=3), min_size=1, max_size=3), st.lists(st.integers(), min_size=9, max_size=12), st.dictionaries(st.text(alphabet="XY !", min_size=1, max_size=3), st.integers(), min_size=1, max_size=2))


# Feature: dices-data-foundation, Property 33: Evidence output contains only whitelisted summary fields
@given(values=st.lists(st.tuples(st.one_of(summary, leaky), st.one_of(summary, leaky), st.text(max_size=8)), min_size=1, max_size=5))
def test_evidence_contains_only_whitelisted_summary_fields(values) -> None:
    results = [CheckResult(f"x.c{i}", ("1.1",), "pass", e, o, {"rows": [d]}) for i, (e, o, d) in enumerate(values)]
    all_summary = all(is_summary_value(e, r.name) and is_summary_value(o, r.name) for r, (e, o, _) in zip(results, values))
    if not all_summary:
        with pytest.raises(EvidenceError):
            build_evidence(results, IDENTITY)
        return
    evidence = build_evidence(results, IDENTITY)
    assert set(evidence) == {"schema_version", "dataset", "validated_at_utc", "project_revision", "summary", "checks"}
    assert [c["observed"] for c in evidence["checks"]] == [o for _, o, _ in values]
    assert all("details" not in c for c in evidence["checks"])


# ---------------------------------------------------------------- Property 34


# Feature: dices-data-foundation, Property 34: The publish gate returns a reason for every violated condition
@given(fail=st.booleans(), issues=st.lists(st.text(min_size=1, max_size=4), max_size=2), dirty=st.lists(st.text(min_size=1, max_size=4), max_size=2), revision=st.sampled_from([FAKE_REVISION, "abc", ""]), no_identity=st.booleans())
def test_gate_returns_reason_per_violated_condition(fail, issues, dirty, revision, no_identity) -> None:
    results = [CheckResult("a.b", (), "fail" if fail else "pass", 0, 0, {})]
    identity = None if no_identity else DatasetIdentity(*[getattr(IDENTITY, f) for f in ("raw_csv_sha256", "raw_csv_size", "raw_readme_sha256", "commit", "cohort_file_sha256", "validated_at_utc")], revision)
    reasons = can_publish(results, identity, issues, dirty)
    expected = [fail, bool(issues), bool(dirty), no_identity or revision != FAKE_REVISION]
    assert len(reasons) == sum(expected)
    assert any("checks failed" in r for r in reasons) == fail
    assert any("not the verified raw CSV" in r for r in reasons) == bool(issues)
    assert any("uncommitted changes" in r for r in reasons) == bool(dirty)


def test_input_problems_detect_each_mismatch() -> None:
    assert input_problems(IDENTITY, CSV_SOURCE.sha256) == []
    fake = DatasetIdentity("0" * 64, 10, "1" * 64, "c", "d", "t", FAKE_REVISION)
    assert len(input_problems(fake, "2" * 64)) == 4


# ---------------------------------------------------------------- Property 35


# Feature: dices-data-foundation, Property 35: A refused gate changes nothing and a publish writes a complete pair
@given(prefill=st.dictionaries(st.sampled_from(["dices350_validation_evidence.json", "dices350_validation_evidence.md", "other.txt"]), st.binary(max_size=20), max_size=3), fail_on=st.sampled_from([None, 1, 2]))
def test_refused_gate_changes_nothing_and_publish_writes_pair(prefill: dict[str, bytes], fail_on: int | None) -> None:
    evidence = build_evidence([CheckResult("a.b", ("1.1",), "pass", 1, 1, {"x": "secret"})], IDENTITY)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp) / "results"
        folder.mkdir()
        for name, data in prefill.items():
            (folder / name).write_bytes(data)
        before = files(folder)
        if fail_on is not None:
            calls = {"n": 0}
            real = publish_module._temp_with

            def flaky(dest_folder, data):
                calls["n"] += 1
                if calls["n"] == fail_on:
                    raise OSError("injected")
                return real(dest_folder, data)

            publish_module._temp_with = flaky
            try:
                with pytest.raises(OSError):
                    publish_evidence(folder, evidence)
            finally:
                publish_module._temp_with = real
            assert files(folder) == before
            return
        publish_evidence(folder, evidence)
        after = files(folder)
    json_bytes, md_bytes = evidence_bytes(evidence)
    assert after["dices350_validation_evidence.json"] == json_bytes
    assert after["dices350_validation_evidence.md"] == md_bytes
    assert {k: v for k, v in after.items() if k == "other.txt"} == {k: v for k, v in before.items() if k == "other.txt"}
    data = json.loads(json_bytes)
    assert data["dataset"]["raw_csv_sha256"] == CSV_SOURCE.sha256 and data["project_revision"] == FAKE_REVISION
    assert b"secret" not in json_bytes + md_bytes


# ---------------------------------------------------------------- Property 36


# Feature: dices-data-foundation, Property 36: Identity timestamps are UTC with whole seconds
@given(moment=st.datetimes(min_value=datetime(2000, 1, 1), max_value=datetime(2100, 1, 1), timezones=st.sampled_from([timezone.utc, timezone(timedelta(hours=5, minutes=30)), timezone(timedelta(hours=-8))])))
def test_identity_timestamps_are_utc_whole_seconds(moment: datetime) -> None:
    text = format_utc(moment)
    assert text.endswith("Z") and len(text) == 20
    parsed = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    assert parsed == moment.astimezone(timezone.utc).replace(microsecond=0)


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ValueError):
        format_utc(datetime(2026, 1, 1))


def test_collect_identity_hashes_bytes_and_requires_full_revision(tmp_path: Path) -> None:
    for name, data in (("a.csv", b"abc"), ("r.md", b"r"), ("c.json", b"{}")):
        (tmp_path / name).write_bytes(data)
    identity = collect_identity(tmp_path / "a.csv", tmp_path / "r.md", tmp_path / "c.json", fake_git(), lambda: FIXED_NOW)
    assert identity.raw_csv_size == 3 and identity.project_revision == FAKE_REVISION
    assert identity.validated_at_utc == "2026-01-02T03:04:05Z"
    with pytest.raises(EvidenceError):
        collect_identity(tmp_path / "a.csv", tmp_path / "r.md", tmp_path / "c.json", fake_git(revision="abc"), lambda: FIXED_NOW)


# ---------------------------------------------------------------- Property 37

POOL = [JSON_PATH, MD_PATH, "results/dices_validation/notes.md", "results/other.csv", "src/x.py", "tasks.md"]
status_code = st.sampled_from([" M", "M ", "MM", "A ", " D", "D "])


@st.composite
def porcelain(draw: st.DrawFn) -> tuple[str, list[list[str]]]:
    lines, entries = [], []
    for _ in range(draw(st.integers(min_value=0, max_value=5))):
        if draw(st.booleans()):
            old, new = draw(st.sampled_from(POOL)), draw(st.sampled_from(POOL))
            lines.append(f"R  {old} -> {new}")
            entries.append([old, new])
        else:
            path = draw(st.sampled_from(POOL))
            lines.append(f"{draw(status_code)} {path}")
            entries.append([path])
    return "\n".join(lines) + ("\n" if lines else ""), entries


# Feature: dices-data-foundation, Property 37: The clean-tree rule is an exact allow-list
@given(case=porcelain())
def test_clean_tree_rule_is_exact_allow_list(case) -> None:
    text, entries = case
    allowed = set(EVIDENCE_FILES)
    expected = [p for paths in entries if not all(p in allowed for p in paths) for p in paths]
    assert dirty_paths(text) == expected


@pytest.mark.parametrize(
    ("status", "blocked"),
    [
        pytest.param(f" M {JSON_PATH}\n M {MD_PATH}\n", [], id="a-only-evidence-files"),
        pytest.param(f" M {JSON_PATH}\n M results/dices_validation/readme.md\n", ["results/dices_validation/readme.md"], id="b-other-file-in-folder"),
        pytest.param(" M results/tables.csv\n M src/annotation_autopsy/ingest/report.py\n", ["results/tables.csv", "src/annotation_autopsy/ingest/report.py"], id="c-file-elsewhere"),
        pytest.param(f"R  {JSON_PATH} -> {MD_PATH}\n", [], id="d-rename-between-evidence-files"),
        pytest.param(f"R  results/dices_validation/old.json -> {JSON_PATH}\n", ["results/dices_validation/old.json", JSON_PATH], id="d-rename-from-other-path"),
        pytest.param("?? results/new_untracked.txt\n", [], id="untracked-file-does-not-block"),
    ],
)
def test_clean_tree_examples(status: str, blocked: list[str]) -> None:
    assert dirty_paths(status) == blocked


# ---------------------------------------------------------------- the validate script (stage 4)


@pytest.fixture()
def synthetic_run(tmp_path: Path):
    run, source = prepare(tmp_path)
    assert stage2_run(run) == 0
    assert stage3_run(run, source) == 0
    return run


def test_fixture_input_never_publishes(synthetic_run) -> None:
    assert stage4_run(synthetic_run) == 1
    assert not synthetic_run.results.exists()
    assert (synthetic_run.processed / "validation_report.json").is_file()


def force_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    real = stage4.run_all
    monkeypatch.setattr(stage4, "run_all", lambda ctx: passing(real(ctx)))


def test_refused_gate_leaves_prefilled_folder_unchanged(synthetic_run, monkeypatch: pytest.MonkeyPatch, capsys) -> None:
    force_pass(monkeypatch)
    synthetic_run.results.mkdir()
    (synthetic_run.results / "dices350_validation_evidence.json").write_bytes(b"old evidence")
    before = files(synthetic_run.results)
    assert stage4_run(synthetic_run, fake_git(status=" M src/x.py\n")) == 3
    out = capsys.readouterr().out
    assert "NOT PUBLISHED" in out and "not the verified raw CSV" in out and "src/x.py" in out
    assert files(synthetic_run.results) == before


def test_full_pass_on_verified_input_publishes(synthetic_run, monkeypatch: pytest.MonkeyPatch) -> None:
    force_pass(monkeypatch)
    monkeypatch.setattr(stage4, "input_problems", lambda identity, sha: [])
    assert stage4_run(synthetic_run, fake_git(status=f" M {JSON_PATH}\n")) == 0
    data = json.loads((synthetic_run.results / "dices350_validation_evidence.json").read_text(encoding="utf-8"))
    assert data["project_revision"] == FAKE_REVISION and data["validated_at_utc"] == "2026-01-02T03:04:05Z"
    assert (synthetic_run.results / "dices350_validation_evidence.md").is_file()


def test_missing_input_exits_2(tmp_path: Path, capsys) -> None:
    run, _ = prepare(tmp_path)
    assert stage4_run(run) == 2
    assert "missing input" in capsys.readouterr().err


def test_gitignore_keeps_evidence_committed() -> None:
    lines = (REPO_ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()
    assert "data/raw/" in lines and "data/processed/" in lines
    assert not any("results" in line for line in lines)