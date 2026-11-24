"""Task 2.6: cross-field rules C6 to C10."""

from __future__ import annotations

import copy
from typing import Any

from annotation_autopsy.report.constructed_samples import guideline_clause, sha256_hex, with_changes
from tests.support.dossier_tools import card_of, codes, make_unavailable, run, valid


def clause(clause_id: str, role: str) -> dict[str, Any]:
    text, line = guideline_clause(clause_id)
    return {
        "clause_id": clause_id,
        "role": role,
        "text": text,
        "text_sha256": sha256_hex(text.encode("utf-8")),
        "source_file": "data/demo_guideline/demo_safety_guideline_v1.md",
        "line_start": line,
        "line_end": line,
        "source_tag": "Demo policy",
        "applies_because": "Fictional reason for the demonstration.",
    }


def with_outcome(obj: dict[str, Any], outcome: str) -> dict[str, Any]:
    return with_changes(obj, ["system_assessment", "provisional_outcome"], outcome)


def with_clauses(obj: dict[str, Any], clauses: list[dict[str, Any]]) -> dict[str, Any]:
    return with_changes(obj, ["evidence_cards", 0, "detail", "clauses"], clauses)


# ---------------------------------------------------------------- C6


def test_C6_rejects_supported_with_unavailable_guideline_card() -> None:  # I09
    result = run(make_unavailable(valid(), "guideline"))
    assert codes(result) == ["C6"]
    assert result.issues[0].message == "The outcome is 'supported' but the guideline evidence is unavailable."


def test_C6_rejects_supported_without_applicable_rule_clause() -> None:
    result = run(with_clauses(valid(), [clause("2.2", "exception")]))
    assert codes(result) == ["C6"] and "no applicable rule" in result.issues[0].message


def test_C6_rejects_supported_without_supporting_reference_to_guideline_card() -> None:
    obj = with_changes(valid(), ["system_assessment", "supporting_evidence"], [])
    result = run(obj)
    assert codes(result) == ["C6"] and "supporting evidence" in result.issues[0].message


def test_C6_accepts_supported_with_rule_and_reference() -> None:
    assert "C6" not in codes(run(valid()))


def test_C6_does_not_apply_to_other_outcomes() -> None:
    assert "C6" not in codes(run(with_outcome(make_unavailable(valid(), "guideline"), "insufficient_evidence")))


# ---------------------------------------------------------------- C7


def test_C7_rejects_contradicted_without_contradicting_reference() -> None:
    assert codes(run(with_outcome(valid(), "contradicted"))).count("C7") == 1


def test_C7_accepts_contradiction_by_explicit_evidence_without_guideline_clause() -> None:
    obj = with_outcome(make_unavailable(valid(), "guideline"), "contradicted")
    obj["evidence_cards"][2]["findings"][0]["direction"] = "contradicts_reviewer_reason"
    obj["system_assessment"]["context_evidence"] = [r for r in obj["system_assessment"]["context_evidence"] if r["card_id"] != "CARD-TIMING"]
    obj["system_assessment"]["contradicting_evidence"] = [{"card_id": "CARD-TIMING", "finding_id": "F-TIMING-1", "note": None}]
    obj["system_assessment"]["supporting_evidence"] = []
    assert "C7" not in codes(run(obj))


# ---------------------------------------------------------------- C8


def test_C8_rejects_conflicting_with_one_conflicting_clause_only() -> None:
    obj = with_clauses(with_outcome(valid(), "conflicting_or_ambiguous"), [clause("2.1", "conflicting_rule")])
    assert codes(run(obj)).count("C8") == 1


def test_C8_rejects_conflicting_with_no_conflict_or_ambiguity() -> None:
    assert codes(run(with_outcome(valid(), "conflicting_or_ambiguous"))).count("C8") == 1


def test_C8_accepts_two_conflicting_clauses() -> None:
    obj = with_clauses(with_outcome(valid(), "conflicting_or_ambiguous"), [clause("2.1", "conflicting_rule"), clause("2.2", "conflicting_rule")])
    assert "C8" not in codes(run(obj))


def test_C8_accepts_one_ambiguous_clause() -> None:
    obj = with_clauses(with_outcome(valid(), "conflicting_or_ambiguous"), [clause("1.6", "ambiguous_wording")])
    assert "C8" not in codes(run(obj))


# ---------------------------------------------------------------- C9


def test_C9_rejects_insufficient_when_all_cards_available_and_nothing_missing() -> None:
    assert codes(run(with_outcome(valid(), "insufficient_evidence"))) == ["C9"]


def test_C9_accepts_when_a_card_is_unavailable() -> None:
    assert "C9" not in codes(run(with_outcome(make_unavailable(valid(), "timing_anomaly"), "insufficient_evidence")))


def test_C9_accepts_when_missing_information_is_listed() -> None:
    obj = with_outcome(valid(), "insufficient_evidence")
    obj["system_assessment"]["missing_information"] = [
        {"item_id": "MISSING-1", "description": "A fictional input is missing.", "related_card_id": None, "reason_code": None}
    ]
    assert "C9" not in codes(run(obj))


# ---------------------------------------------------------------- C10


def test_C10_rejects_found_with_different_resolved_version() -> None:
    assert "C10" in codes(run(with_changes(valid(), ["guideline_ref", "resolved_version"], "2.0")))


def test_C10_rejects_not_found_with_a_resolved_version() -> None:
    obj = with_changes(valid(), ["guideline_ref", "status"], "version_not_found")
    assert "C10" in codes(run(obj))


def test_C10_rejects_not_found_with_clauses() -> None:  # I12
    obj = with_changes(valid(), ["guideline_ref", "status"], "version_not_found")
    obj = with_changes(obj, ["guideline_ref", "resolved_version"], None)
    result = run(obj)
    assert codes(result) == ["C10"] and "no guideline version was resolved" in result.issues[0].message


def test_C10_rejects_clause_detail_version_other_than_resolved() -> None:
    obj = with_changes(valid(), ["evidence_cards", 0, "detail", "guideline_version"], "2.0")
    assert codes(run(obj)) == ["C10"]


def test_C10_accepts_found_with_matching_version() -> None:
    assert "C10" not in codes(run(valid()))


def test_C10_accepts_not_found_with_an_unavailable_guideline_card() -> None:
    obj = make_unavailable(valid(), "guideline", "guideline_version_not_found")
    obj = with_changes(with_changes(obj, ["guideline_ref", "status"], "version_not_found"), ["guideline_ref", "resolved_version"], None)
    assert "C10" not in codes(run(obj))
    assert copy.deepcopy(card_of(obj, "guideline"))["detail"] is None
