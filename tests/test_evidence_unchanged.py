"""Evidence output unchanged by the working-report additions (dev-benchmark-tools, Requirement 27)."""
from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

import validate_dices as stage4
from annotation_autopsy.ingest import report as report_module
from annotation_autopsy.ingest.checks.base import CheckResult
from annotation_autopsy.ingest.evidence import EVIDENCE_JSON, EVIDENCE_MD, DatasetIdentity, build_evidence
from annotation_autopsy.ingest.publish import evidence_bytes
from annotation_autopsy.ingest.sources import CSV_SOURCE, README_SOURCE
from tests.support.pipeline import FAKE_REVISION, fake_git, prepare, stage2_run, stage3_run, stage4_run

HASH_KEYS = ("operational_table_sha256", "source_raw_csv_sha256")
IDENTITY = DatasetIdentity(CSV_SOURCE.sha256, CSV_SOURCE.size, README_SOURCE.sha256, "c" * 40, "d" * 64, "2026-01-02T03:04:05Z", FAKE_REVISION)
passing_result = st.builds(
    CheckResult,
    name=st.from_regex(r"[a-z]{1,6}\.[a-z_]{1,8}", fullmatch=True),
    requirements=st.lists(st.from_regex(r"[0-9]{1,2}\.[0-9]{1,2}", fullmatch=True), min_size=1, max_size=2).map(tuple),
    status=st.just("pass"),
    expected=st.integers(0, 50),
    observed=st.integers(0, 50),
    details=st.just({}),
)


@pytest.fixture(autouse=True)
def no_real_git(monkeypatch: pytest.MonkeyPatch) -> None:
    def blocked(*args, **kwargs):
        raise AssertionError("a real subprocess call was attempted in a test")

    monkeypatch.setattr(subprocess, "run", blocked)


# Feature: dev-benchmark-tools, Property 35: Evidence output unchanged
@given(results=st.lists(passing_result, min_size=1, max_size=5, unique_by=lambda r: r.name))
def test_evidence_takes_no_report_fields(results: list[CheckResult]) -> None:
    json_bytes, md_bytes = evidence_bytes(build_evidence(results, IDENTITY))
    for key in HASH_KEYS:
        assert key.encode() not in json_bytes and key.encode() not in md_bytes


def _publish_once(root: Path, monkeypatch: pytest.MonkeyPatch, with_hashes: bool) -> tuple[bytes, bytes]:
    run, source = prepare(root)
    assert stage2_run(run) == 0 and stage3_run(run, source) == 0
    real_run_all = stage4.run_all
    real_write = report_module.write_reports
    with monkeypatch.context() as patch:
        patch.setattr(
            stage4, "run_all", lambda ctx: [CheckResult(r.name, r.requirements, "pass", r.expected, r.observed, r.details) for r in real_run_all(ctx)]
        )
        patch.setattr(stage4, "input_problems", lambda identity, sha: [])
        if not with_hashes:
            patch.setattr(stage4, "write_reports", lambda results, j, m, extra=None: real_write(results, j, m))
        assert stage4_run(run, fake_git(status="")) == 0
    report = (run.processed / stage4.REPORT_JSON).read_text(encoding="utf-8")
    assert all((key in report) == with_hashes for key in HASH_KEYS)
    return (run.results / EVIDENCE_JSON).read_bytes(), (run.results / EVIDENCE_MD).read_bytes()


def test_published_evidence_is_byte_identical_with_and_without_the_new_fields(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with_hashes = _publish_once(tmp_path / "with", monkeypatch, with_hashes=True)
    without = _publish_once(tmp_path / "without", monkeypatch, with_hashes=False)
    assert with_hashes == without
    for blob in with_hashes:
        for key in HASH_KEYS:
            assert key.encode() not in blob