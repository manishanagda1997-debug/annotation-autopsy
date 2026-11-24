"""Task 4.1: the ImportResult contract and the decision summary types."""

from __future__ import annotations

import dataclasses

import pytest

from annotation_autopsy.app.decision_summary import AmbiguousDecision, CurrentDecision, DecisionRecord, DecisionSummary
from annotation_autopsy.app.import_result import (
    ImportContractError,
    find_selectable,
    import_result_from_dict,
    import_result_to_dict,
    needs_mapping,
    selectable_submissions,
)
from tests.support.vm_tools import sample_import


def keys(submissions: tuple) -> list[str]:
    return [s.key.text for s in submissions]


def test_select_lists_only_rejected_and_disputed() -> None:
    assert keys(selectable_submissions(sample_import())) == ["DEMO-T-001/DEMO-A-001", "DEMO-T-002/DEMO-A-002", "DEMO-T-005"]


def test_accepted_submissions_are_not_listed() -> None:
    assert "DEMO-T-003/DEMO-A-003" not in keys(selectable_submissions(sample_import()))
    assert find_selectable(sample_import(), "DEMO-T-003", "DEMO-A-003") is None


def test_unmapped_value_submissions_appear_only_in_needs_mapping() -> None:
    result = sample_import()
    assert keys(needs_mapping(result)) == ["DEMO-T-004/DEMO-A-004"]
    assert "DEMO-T-004/DEMO-A-004" not in keys(selectable_submissions(result))


def test_unmapped_submission_is_never_selectable() -> None:
    assert find_selectable(sample_import(), "DEMO-T-004", "DEMO-A-004") is None


def test_ambiguous_submission_is_selectable_and_marked() -> None:
    chosen = find_selectable(sample_import(), "DEMO-T-005", None)
    assert chosen is not None and chosen.qc_status == "ambiguous" and chosen.reason_code == "qc_join_ambiguous"


def test_submission_without_a_review_record_has_no_class_and_is_not_listed() -> None:
    raw = import_result_to_dict(sample_import())
    raw["submissions"][0].update(qc_status="no_matching_record", reason_code="qc_no_matching_record", reviewer_decision=None, decision_class=None)
    result = import_result_from_dict(raw)
    assert "DEMO-T-001/DEMO-A-001" not in keys(selectable_submissions(result))


def test_no_submission_has_a_guessed_decision_class() -> None:
    raw = import_result_to_dict(sample_import())
    raw["unmapped_values"] = []  # the unmapped submission now has neither a class nor an unmapped entry
    with pytest.raises(ImportContractError, match="not listed as unmapped"):
        import_result_from_dict(raw)


def test_import_result_rejects_decision_class_outside_the_three() -> None:
    raw = import_result_to_dict(sample_import())
    raw["submissions"][0]["decision_class"] = "pending"
    with pytest.raises(ImportContractError, match="outside the three"):
        import_result_from_dict(raw)


def test_import_result_rejects_demographic_keys() -> None:
    raw = import_result_to_dict(sample_import())
    raw["submissions"][0]["rater_gender"] = "x"
    with pytest.raises(ImportContractError, match="demographic"):
        import_result_from_dict(raw)


def test_import_result_rejects_a_missing_sidecar_without_its_reason_code() -> None:
    raw = import_result_to_dict(sample_import())
    raw["sidecar"] = {"status": "missing", "reason_code": None}
    with pytest.raises(ImportContractError):
        import_result_from_dict(raw)


def test_import_result_rejects_mismatched_guideline_and_qc_codes() -> None:
    raw = import_result_to_dict(sample_import())
    raw["guideline_versions"][0] = {"requested_version": "9.9", "status": "version_not_found", "reason_code": None}
    with pytest.raises(ImportContractError):
        import_result_from_dict(raw)
    raw = import_result_to_dict(sample_import())
    raw["submissions"][0]["reason_code"] = "qc_join_ambiguous"
    with pytest.raises(ImportContractError):
        import_result_from_dict(raw)


def test_import_result_round_trips_through_plain_data() -> None:
    result = sample_import()
    assert import_result_from_dict(import_result_to_dict(result)) == result


def test_incomplete_import_result_is_refused_with_a_contract_error() -> None:
    with pytest.raises(ImportContractError, match="incomplete"):
        import_result_from_dict({"files": []})


def test_decision_summary_types_are_immutable() -> None:
    record = DecisionRecord("D1", "D1.decision.json", "uphold_reviewer_decision", "2026-01-16T09:00:00Z", "qa_lead", None)
    summary = DecisionSummary(current=CurrentDecision(record))
    for obj in (record, summary):
        with pytest.raises(dataclasses.FrozenInstanceError):
            obj.decision_id = "x"  # type: ignore[misc]
    assert summary.state == "current"
    assert DecisionSummary(ambiguous=AmbiguousDecision("t", (record, record))).state == "ambiguous"
    assert DecisionSummary().state == "none"
    with pytest.raises(ValueError):
        DecisionSummary(current=CurrentDecision(record), ambiguous=AmbiguousDecision("t", (record,)))
