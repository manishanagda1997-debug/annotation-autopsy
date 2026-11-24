"""Task 2.8: cross-field rules C15 to C19."""

from __future__ import annotations

from typing import Any

from annotation_autopsy.report.constructed_samples import with_changes
from tests.support.dossier_tools import card_of, codes, make_partial, make_unavailable, run, set_timing_finding, valid

BENCHMARK = {
    "benchmark_id": "DEMO-BENCH-001",
    "name": "Fictional public benchmark",
    "relevance_statement": "The benchmark covers a different kind of task.",
    "relevant_to_task": False,
}


def with_irrelevant_benchmark(obj: dict[str, Any], *, available: bool = False, reason: str = "peer_expert_benchmark_not_relevant") -> dict[str, Any]:
    result = make_unavailable(obj, "peer_expert_reference", reason)
    card = card_of(result, "peer_expert_reference")
    card["detail"] = {"reference_kind": "identified_benchmark", "benchmark": dict(BENCHMARK), "peer": None, "expert": None}
    if available:
        card.update(availability="available", unavailable_parts=[], summary="x", what_it_supports=["x"])
    return result


def time_related(obj: dict[str, Any]) -> dict[str, Any]:
    obj = with_changes(obj, ["reviewer_record", "reason_category"], "time_related")
    return with_changes(obj, ["reviewer_record", "reason_category_source"], "sidecar column reason_type")


# ---------------------------------------------------------------- C15


def test_C15_rejects_not_relevant_benchmark_on_an_available_card() -> None:
    result = run(with_irrelevant_benchmark(valid(), available=True))
    assert "C15" in codes(result) and any("must be unavailable" in i.message for i in result.issues)


def test_C15_rejects_not_relevant_benchmark_with_other_reason_code() -> None:
    result = run(with_irrelevant_benchmark(valid(), reason="peer_expert_no_data"))
    assert codes(result) == ["C15"] and "every unavailable part" in result.issues[0].message


def test_C15_rejects_identified_benchmark_without_benchmark_object() -> None:
    obj = with_changes(valid(), ["evidence_cards", 1, "detail", "reference_kind"], "identified_benchmark")
    assert codes(run(obj)) == ["C15"]


def test_C15_rejects_not_relevant_benchmark_that_still_shows_figures() -> None:
    obj = with_irrelevant_benchmark(valid())
    obj["evidence_cards"][1]["detail"]["peer"] = valid()["evidence_cards"][1]["detail"]["peer"]
    assert "C15" in codes(run(obj))


def test_C15_accepts_not_relevant_benchmark_with_unavailable_card() -> None:
    result = run(with_irrelevant_benchmark(valid()))
    assert codes(result) == [] and result.ok


# ---------------------------------------------------------------- C16


def test_C16_rejects_duration_basis_none_with_short_duration_part_available() -> None:
    obj = with_changes(valid(), ["evidence_cards", 2, "detail", "duration_basis"], "none")
    assert codes(run(obj)) == ["C16"]


def test_C16_accepts_duration_basis_none_with_short_duration_unavailable() -> None:
    obj = make_partial(valid(), "timing_anomaly", "short_duration", "timing_data_unavailable")
    obj = with_changes(obj, ["evidence_cards", 2, "detail", "duration_basis"], "none")
    assert "C16" not in codes(run(obj))


# ---------------------------------------------------------------- C17


def test_C17_rejects_peer_code_in_a_timing_part() -> None:
    obj = make_partial(valid(), "timing_anomaly", "timing_variation", "peer_data_missing")
    assert codes(run(obj)) == ["C17"]


def test_C17_rejects_timing_code_in_a_guideline_part() -> None:
    obj = make_partial(valid(), "guideline", "guideline_version", "timing_data_unavailable")
    assert "C17" in codes(run(obj))


def test_C17_rejects_qc_code_in_a_card_part() -> None:
    result = run(make_partial(valid(), "peer_expert_reference", "peer_reference", "qc_sidecar_missing"))
    assert codes(result) == ["C17"] and "reviewer record" in result.issues[0].message


def test_C17_rejects_single_submission_code_on_short_duration() -> None:
    result = run(make_partial(valid(), "timing_anomaly", "short_duration", "timing_single_submission"))
    assert codes(result) == ["C17"] and "short_duration" in result.issues[0].message


def test_C17_accepts_each_code_in_its_own_context() -> None:
    cases = [
        ("timing_anomaly", "timing_variation", "timing_single_submission"),
        ("timing_anomaly", "short_duration", "timing_no_reference_data"),
        ("timing_anomaly", "short_duration", "timing_data_unavailable"),
        ("peer_expert_reference", "peer_reference", "peer_data_missing"),
        ("peer_expert_reference", "expert_reference", "expert_data_missing"),
        ("peer_expert_reference", "peer_reference", "peer_expert_no_data"),
        ("guideline", "applicable_clauses", "guideline_no_applicable_clause"),
        ("guideline", "guideline_version", "guideline_version_not_found"),
        ("guideline", "guideline_version", "guideline_manifest_missing"),
    ]
    for card_type, part, reason in cases:
        assert "C17" not in codes(run(make_partial(valid(), card_type, part, reason))), (part, reason)


def test_C17_rejects_peer_data_missing_on_the_expert_part() -> None:
    assert "C17" in codes(run(make_partial(valid(), "peer_expert_reference", "expert_reference", "peer_data_missing")))


# ---------------------------------------------------------------- C18


def test_C18_rejects_clause_text_changed_with_hash_unchanged() -> None:  # I11
    path = ["evidence_cards", 0, "detail", "clauses", 0, "text"]
    original = valid()["evidence_cards"][0]["detail"]["clauses"][0]["text"]
    result = run(with_changes(valid(), path, original + " (changed)"))
    assert codes(result) == ["C18"] and "does not match its text" in result.issues[0].message


def test_C18_accepts_hash_of_utf8_text_as_stored() -> None:
    assert "C18" not in codes(run(valid()))


def test_C18_accepts_an_uppercase_hash_of_the_same_text() -> None:
    path = ["evidence_cards", 0, "detail", "clauses", 0, "text_sha256"]
    upper = valid()["evidence_cards"][0]["detail"]["clauses"][0]["text_sha256"].upper()
    assert "C18" not in codes(run(with_changes(valid(), path, upper)))


# ---------------------------------------------------------------- C19


def test_C19_rejects_timing_contradiction_when_category_is_not_time_related() -> None:  # I19
    obj = set_timing_finding(valid(), "contradicts_reviewer_reason", "contradicting_evidence")
    obj = with_changes(with_changes(obj, ["reviewer_record", "reason_category"], "not_time_related"), ["reviewer_record", "reason_category_source"], "sidecar column reason_type")
    result = run(obj)
    assert codes(result) == ["C19"] and "time related" in result.issues[0].message


def test_C19_rejects_timing_support_when_category_is_null() -> None:  # I20
    assert codes(run(set_timing_finding(valid(), "supports_reviewer_reason", "supporting_evidence"))) == ["C19"]


def test_C19_rejects_timing_contradiction_when_record_is_unavailable() -> None:  # I21
    record = dict(valid()["reviewer_record"])
    record.update(availability="unavailable", reason_code="qc_sidecar_missing", reviewer_id=None, reviewer_decision=None, decision_class=None, reviewer_reason=None, guideline_version=None, reviewed_at=None)
    obj = with_changes(set_timing_finding(valid(), "contradicts_reviewer_reason", "contradicting_evidence"), ["reviewer_record"], record)
    assert codes(run(obj)) == ["C19"]


def test_C19_rejects_timing_support_when_record_is_ambiguous() -> None:
    record = dict(valid()["reviewer_record"])
    record.update(availability="ambiguous", reason_code="qc_join_ambiguous", reviewer_id=None, reviewer_decision=None, decision_class=None, reviewer_reason=None, guideline_version=None, reviewed_at=None)
    obj = with_changes(set_timing_finding(valid(), "supports_reviewer_reason", "supporting_evidence"), ["reviewer_record"], record)
    assert codes(run(obj)) == ["C19"]


def test_C19_accepts_timing_support_when_category_is_time_related() -> None:  # S21
    obj = set_timing_finding(time_related(valid()), "supports_reviewer_reason", "supporting_evidence")
    assert codes(run(obj)) == []


def test_C19_accepts_context_only_timing_in_every_other_state() -> None:  # S22, S23
    assert codes(run(valid())) == []
    not_time = with_changes(with_changes(valid(), ["reviewer_record", "reason_category"], "not_time_related"), ["reviewer_record", "reason_category_source"], "sidecar column reason_type")
    assert codes(run(not_time)) == []
