"""Task 2.5: cross-field rules C1 to C5."""

from __future__ import annotations

import copy

from annotation_autopsy.report.constructed_samples import with_changes
from tests.support.dossier_tools import card_of, codes, make_partial, make_unavailable, run, set_timing_finding, valid

# ---------------------------------------------------------------- C1


def test_C1_rejects_two_timing_cards_and_no_peer_expert_card() -> None:  # I15
    obj = valid()
    peer = card_of(obj, "peer_expert_reference")
    obj["evidence_cards"][1] = copy.deepcopy(card_of(obj, "timing_anomaly"))
    obj["evidence_cards"][1]["card_id"] = "CARD-TIMING-2"
    obj["system_assessment"]["context_evidence"] = [r for r in obj["system_assessment"]["context_evidence"] if r["card_id"] != peer["card_id"]]
    result = run(obj)
    assert set(codes(result)) == {"C1"}
    assert len(result.issues) == 2 and all(i.error_view == "E5" for i in result.issues)


def test_C1_rejects_duplicate_card_id() -> None:
    obj = with_changes(valid(), ["evidence_cards", 1, "card_id"], "CARD-GUIDELINE")
    result = run(obj)
    assert "C1" in codes(result) and any("card id" in i.message for i in result.issues)


def test_C1_rejects_duplicate_finding_id_in_a_card() -> None:
    obj = valid()
    obj["evidence_cards"][0]["findings"].append(copy.deepcopy(obj["evidence_cards"][0]["findings"][0]))
    assert "C1" in codes(run(obj))


def test_C1_accepts_one_card_of_each_type() -> None:
    assert "C1" not in codes(run(valid()))


# ---------------------------------------------------------------- C2


def test_C2_rejects_available_card_with_unavailable_parts() -> None:
    part = {"part": "peer_reference", "reason_code": "peer_data_missing", "missing_inputs": [], "detail": None}
    obj = with_changes(valid(), ["evidence_cards", 1, "unavailable_parts"], [part])
    assert codes(run(obj)) == ["C2"]


def test_C2_rejects_unavailable_card_with_findings() -> None:  # I16
    obj = make_unavailable(valid(), "peer_expert_reference")
    obj["evidence_cards"][1]["findings"] = [{"finding_id": "F-X", "part": "peer_reference", "text": "x", "direction": "context_only"}]
    assert codes(run(obj)) == ["C2"]


def test_C2_rejects_unavailable_card_with_detail() -> None:
    obj = make_unavailable(valid(), "timing_anomaly")
    obj["evidence_cards"][2]["detail"] = valid()["evidence_cards"][2]["detail"]
    assert codes(run(obj)) == ["C2"]


def test_C2_rejects_unavailable_card_with_summary() -> None:
    obj = with_changes(make_unavailable(valid(), "timing_anomaly"), ["evidence_cards", 2, "summary"], "still here")
    assert codes(run(obj)) == ["C2"]


def test_C2_rejects_unavailable_card_missing_a_part() -> None:
    obj = make_unavailable(valid(), "timing_anomaly")
    obj["evidence_cards"][2]["unavailable_parts"].pop()
    result = run(obj)
    assert codes(result) == ["C2"] and "unusual_gaps" in result.issues[0].message


def test_C2_rejects_partial_card_without_unavailable_part() -> None:
    obj = with_changes(valid(), ["evidence_cards", 1, "availability"], "partially_available")
    assert codes(run(obj)) == ["C2"]


def test_C2_rejects_partial_card_without_finding_or_detail() -> None:
    obj = make_partial(valid(), "peer_expert_reference", "expert_reference", "expert_data_missing")
    obj["evidence_cards"][1]["findings"] = []
    obj["evidence_cards"][1]["detail"] = None
    obj["system_assessment"]["context_evidence"] = [r for r in obj["system_assessment"]["context_evidence"] if r["card_id"] != "CARD-PEER-EXPERT"]
    assert codes(run(obj)) == ["C2"]


def test_C2_accepts_each_valid_availability_shape() -> None:
    assert "C2" not in codes(run(valid()))
    assert "C2" not in codes(run(make_unavailable(valid(), "timing_anomaly")))
    assert "C2" not in codes(run(make_partial(valid(), "peer_expert_reference", "expert_reference", "expert_data_missing")))


# ---------------------------------------------------------------- C3


def test_C3_rejects_empty_cannot_establish() -> None:  # I14
    result = run(with_changes(valid(), ["evidence_cards", 0, "cannot_establish"], []))
    assert codes(result) == ["C3"] and "cannot establish" in result.issues[0].message


def test_C3_rejects_empty_supports_on_available_card() -> None:
    assert codes(run(with_changes(valid(), ["evidence_cards", 2, "what_it_supports"], []))) == ["C3"]


def test_C3_accepts_empty_supports_on_unavailable_card() -> None:
    assert "C3" not in codes(run(make_unavailable(valid(), "timing_anomaly")))


# ---------------------------------------------------------------- C4


def test_C4_rejects_reference_to_unknown_card() -> None:
    obj = with_changes(valid(), ["system_assessment", "supporting_evidence", 0, "card_id"], "CARD-NOPE")
    assert "C4" in codes(run(obj))


def test_C4_rejects_reference_to_unknown_finding() -> None:
    obj = with_changes(valid(), ["system_assessment", "supporting_evidence", 0, "finding_id"], "F-NOPE")
    assert "C4" in codes(run(obj))


def test_C4_rejects_finding_in_two_lists() -> None:
    obj = valid()
    obj["system_assessment"]["context_evidence"].append(copy.deepcopy(obj["system_assessment"]["supporting_evidence"][0]))
    result = run(obj)
    assert set(codes(result)) == {"C4"} and any("more than one evidence list" in i.message for i in result.issues)


def test_C4_rejects_supporting_finding_listed_as_contradicting() -> None:  # I25
    obj = valid()
    obj["system_assessment"]["contradicting_evidence"] = obj["system_assessment"]["supporting_evidence"]
    obj["system_assessment"]["supporting_evidence"] = []
    result = run(obj)
    assert "C4" in codes(result) and any("supports_reviewer_reason" in i.message for i in result.issues)


def test_C4_rejects_context_only_finding_listed_as_supporting() -> None:
    obj = set_timing_finding(valid(), "context_only", "supporting_evidence")
    assert "C4" in codes(run(obj))


def test_C4_accepts_direction_matching_lists() -> None:
    assert "C4" not in codes(run(valid()))


def test_C4_accepts_a_card_level_reference_without_finding() -> None:
    obj = valid()
    obj["system_assessment"]["context_evidence"].append({"card_id": "CARD-TIMING", "finding_id": None, "note": None})
    assert "C4" not in codes(run(obj))


# ---------------------------------------------------------------- C5


def test_C5_rejects_peer_finding_that_supports() -> None:  # I10
    obj = with_changes(valid(), ["evidence_cards", 1, "findings", 0, "direction"], "supports_reviewer_reason")
    assert "C5" in codes(run(obj))


def test_C5_rejects_expert_finding_that_contradicts() -> None:
    obj = valid()
    obj["evidence_cards"][1]["findings"].append(
        {"finding_id": "F-EXPERT-1", "part": "expert_reference", "text": "The expert label differs.", "direction": "contradicts_reviewer_reason"}
    )
    assert "C5" in codes(run(obj))


def test_C5_accepts_context_only_peer_findings() -> None:
    assert "C5" not in codes(run(valid()))
