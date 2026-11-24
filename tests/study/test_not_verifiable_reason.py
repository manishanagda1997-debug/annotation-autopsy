"""Mandatory reason of a not_verifiable study check result (central rule, evidence JSON and Markdown)."""

from __future__ import annotations

import dataclasses
import json

import pytest

from annotation_autopsy.ingest.study.checks.base import MAX_REASON_LENGTH, StudyCheckResult
from annotation_autopsy.ingest.study.checks.generic import SOURCE_ROWS_NO_FIGURE_REASON
from annotation_autopsy.ingest.study.checks.privacyalign import GOLD_NO_FIGURE_REASON
from annotation_autopsy.ingest.study.evidence import EvidenceError, build_study_evidence, render_study_markdown
from annotation_autopsy.ingest.study.identity import RawFileIdentity, StudyIdentity
from tests.fixtures import study_synthetic as fx

REASON_A = "The published total is unavailable, so the observed count cannot be compared."
REASON_B = "The author definition is unchecked, so the figure cannot be used."


def _identity() -> StudyIdentity:
    return StudyIdentity(
        "synthetic-dataset", fx.REVISION, (RawFileIdentity("a.csv", 3, "d" * 64),), "2025-01-01T00:00:00Z", "c" * 40
    )


def _result(name: str, status: str, reason: str | None = None) -> StudyCheckResult:
    return StudyCheckResult(name, ("10.1",), status, 5, 4, {"row": "secret"}, ("src",), reason)  # type: ignore[arg-type]


def _build(results: list[StudyCheckResult]) -> dict:
    return build_study_evidence(results, _identity(), fx.dataset_record())


@pytest.mark.parametrize("reason", [None, "", "   ", "two\nlines", "x" * (MAX_REASON_LENGTH + 1)])
def test_not_verifiable_without_a_valid_reason_is_refused_at_construction(reason: str | None) -> None:
    with pytest.raises(ValueError, match="a.one"):
        _result("a.one", "not_verifiable", reason)


@pytest.mark.parametrize("status", ["pass", "fail", "reported_difference"])
def test_other_statuses_take_no_reason_and_keep_their_json(status: str) -> None:
    assert "reason" not in _result("a.one", status).to_json()
    with pytest.raises(ValueError, match="only a not_verifiable"):
        _result("a.one", status, REASON_A)


def test_evidence_builder_refuses_a_result_that_bypassed_construction() -> None:
    bad = _result("a.one", "not_verifiable", REASON_A)
    object.__setattr__(bad, "reason", None)
    with pytest.raises(EvidenceError, match="a.one"):
        _build([bad])


def test_renderer_refuses_evidence_without_a_reason() -> None:
    data = _build([_result("a.one", "not_verifiable", REASON_A)])
    del data["checks"][0]["reason"]
    with pytest.raises(EvidenceError, match="a.one"):
        render_study_markdown(data)


def test_reason_is_stored_in_the_json_only_for_not_verifiable() -> None:
    data = _build([_result("a.ok", "pass"), _result("a.one", "not_verifiable", REASON_A), _result("a.two", "reported_difference")])
    by_name = {c["name"]: c for c in data["checks"]}
    assert by_name["a.one"]["reason"] == REASON_A
    assert "reason" not in by_name["a.ok"] and "reason" not in by_name["a.two"]
    assert by_name["a.one"]["author_sources"] == ["src"]
    assert data["schema_version"] == 1 and "secret" not in json.dumps(data)


def test_markdown_shows_each_reason_beside_its_own_check() -> None:
    data = _build([_result("a.one", "not_verifiable", REASON_A), _result("a.ok", "pass"), _result("a.two", "not_verifiable", REASON_B)])
    lines = render_study_markdown(data).splitlines()
    assert f"- a.one: {REASON_A}" in lines and f"- a.two: {REASON_B}" in lines
    assert not any(line.startswith("- a.ok") for line in lines)
    assert lines.index(f"- a.one: {REASON_A}") < lines.index(f"- a.two: {REASON_B}")


def test_markdown_without_not_verifiable_keeps_its_line() -> None:
    md = render_study_markdown(_build([_result("a.ok", "pass")]))
    assert "Not verifiable: []" in md.splitlines()


def test_replace_keeps_the_rule() -> None:
    ok = _result("a.one", "not_verifiable", REASON_A)
    with pytest.raises(ValueError):
        dataclasses.replace(ok, reason=None)


def test_check_reasons_are_valid_single_lines() -> None:
    for text in (SOURCE_ROWS_NO_FIGURE_REASON, GOLD_NO_FIGURE_REASON):
        assert _result("a.one", "not_verifiable", text).reason == text
