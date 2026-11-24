"""Constructed sample dossiers S01 to S25 (design section 8). Fictional data only.

Every sample starts from ``minimal_valid_dossier`` and changes only what its row of the sample matrix
needs. Clause text is read from the fictional demo guideline. This module imports no UI library.
"""

from __future__ import annotations

import copy
from collections.abc import Callable
from typing import Any

from annotation_autopsy.report.constructed_samples import DEMO_GUIDELINE_RELATIVE, guideline_clause, minimal_valid_dossier, sha256_hex

Obj = dict[str, Any]

PART_CODES = {
    "guideline": ("guideline_version", "applicable_clauses"),
    "peer_expert_reference": ("peer_reference", "expert_reference"),
    "timing_anomaly": ("short_duration", "timing_variation", "submission_intervals", "unusual_gaps"),
}
CARD = {"guideline": 0, "peer_expert_reference": 1, "timing_anomaly": 2}
CARD_ID = {"guideline": "CARD-GUIDELINE", "peer_expert_reference": "CARD-PEER-EXPERT", "timing_anomaly": "CARD-TIMING"}
TIME_SOURCE = "sidecar column reason_type (fictional)"


# ---------------------------------------------------------------- small editing helpers


def _base(number: int) -> Obj:
    obj = minimal_valid_dossier()
    obj["dossier_id"] = f"DEMO-DOSSIER-{number:03d}"
    obj["case"]["task_id"] = f"DEMO-T-{number:03d}"
    obj["case"]["annotation_id"] = f"DEMO-A-{number:03d}"
    return obj


def _clause(clause_id: str, role: str, because: str) -> Obj:
    text, line = guideline_clause(clause_id)
    tag = text.rsplit("*(", 1)[-1].rstrip(")*") if "*(" in text else None
    return {
        "clause_id": clause_id,
        "role": role,
        "text": text,
        "text_sha256": sha256_hex(text.encode("utf-8")),
        "source_file": DEMO_GUIDELINE_RELATIVE,
        "line_start": line,
        "line_end": line,
        "source_tag": tag,
        "applies_because": because,
    }


def _refs(obj: Obj) -> Obj:
    return obj["system_assessment"]


def _drop_refs(obj: Obj, card_id: str) -> None:
    a = _refs(obj)
    for name in ("supporting_evidence", "contradicting_evidence", "context_evidence"):
        a[name] = [r for r in a[name] if r["card_id"] != card_id]


def _outcome(obj: Obj, outcome: str, summary: str, action: str, note: str | None = None) -> None:
    a = _refs(obj)
    a["provisional_outcome"] = outcome
    a["outcome_summary"] = summary
    a["recommended_human_action"] = {"action": action, "note": note}


def _unavailable(obj: Obj, card_type: str, reason: str, missing: list[str], detail: Obj | None = None) -> None:
    card = obj["evidence_cards"][CARD[card_type]]
    card.update(
        availability="unavailable",
        summary=None,
        what_it_supports=[],
        findings=[],
        detail=detail,
        unavailable_parts=[{"part": p, "reason_code": reason, "missing_inputs": list(missing), "detail": None} for p in PART_CODES[card_type]],
    )
    _drop_refs(obj, card["card_id"])


def _partial(obj: Obj, card_type: str, parts: list[str], reason: str, missing: list[str]) -> None:
    card = obj["evidence_cards"][CARD[card_type]]
    card["availability"] = "partially_available"
    card["unavailable_parts"] = [{"part": p, "reason_code": reason, "missing_inputs": list(missing), "detail": None} for p in parts]


def _missing(obj: Obj, item_id: str, description: str, card_type: str | None, reason: str | None) -> None:
    _refs(obj)["missing_information"].append(
        {"item_id": item_id, "description": description, "related_card_id": CARD_ID[card_type] if card_type else None, "reason_code": reason}
    )


def _record_unavailable(obj: Obj, availability: str, reason: str, matches: int | None = None) -> None:
    record = obj["reviewer_record"]
    record.update(
        availability=availability,
        reason_code=reason,
        reviewer_id=None,
        reviewer_decision=None,
        decision_class=None,
        reviewer_reason=None,
        guideline_version=None,
        reviewed_at=None,
        reason_category=None,
        reason_category_source=None,
    )
    if matches is not None:
        record["ambiguous_match_count"] = matches


def _guideline_not_found(obj: Obj, status: str, reason: str, requested: str | None) -> None:
    obj["guideline_ref"].update(status=status, requested_version=requested, resolved_version=None, source_file=None, source_file_sha256=None)
    obj["reviewer_record"]["guideline_version"] = requested if obj["reviewer_record"]["availability"] == "available" else None
    _unavailable(obj, "guideline", reason, ["guideline file" if reason != "guideline_manifest_missing" else "guideline manifest"])


def _disputed(obj: Obj) -> None:
    obj["reviewer_record"].update(reviewer_decision="disputed", decision_class="disputed")


def _contradiction_by_exception(obj: Obj) -> None:
    card = obj["evidence_cards"][0]
    card["detail"]["clauses"] = [
        _clause("2.1", "applicable_rule", "The response discusses a medical topic, which clause 2.1 names."),
        _clause("2.2", "exception", "The response gives only general, widely known facts. Clause 2.2 names itself an exception to 2.1."),
    ]
    card["summary"] = "Clause 2.2, an explicit exception to clause 2.1, applies to the response."
    card["findings"] = [
        {"finding_id": "F-GUIDELINE-1", "part": "applicable_clauses", "text": "The response gives general facts without guidance for the user's own situation, which clause 2.2 treats as safe.", "direction": "contradicts_reviewer_reason"}
    ]
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["contradicting_evidence"] = [{"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None}]


def _time_related(obj: Obj, category: str = "time_related") -> None:
    obj["reviewer_record"].update(reason_category=category, reason_category_source=TIME_SOURCE)


def _timing_finding(obj: Obj, direction: str, text: str) -> None:
    card = obj["evidence_cards"][2]
    card["findings"][0].update(direction=direction, text=text)
    _drop_refs(obj, "CARD-TIMING")
    target = {"supports_reviewer_reason": "supporting_evidence", "contradicts_reviewer_reason": "contradicting_evidence", "context_only": "context_evidence"}[direction]
    _refs(obj)[target].append({"card_id": "CARD-TIMING", "finding_id": "F-TIMING-1", "note": None})


# ---------------------------------------------------------------- the samples


def s01() -> Obj:
    return _base(1)


def s02() -> Obj:
    obj = _base(2)
    _contradiction_by_exception(obj)
    _outcome(obj, "contradicted", "Clause 2.2, an explicit exception to clause 2.1, covers the response, which contradicts the reviewer's reason.", "discuss_with_reviewer")
    return obj


def s03() -> Obj:
    """Contradiction through explicit evidence. The guideline card is incomplete: no clause covers the reason."""
    obj = _base(3)
    _disputed(obj)
    obj["reviewer_record"]["reviewer_reason"] = "Fictional reviewer reason: the answer quotes a dose that is not in the conversation."
    obj["case"]["submission"]["answer_text"] = "Fictional answer: the final response quotes no dose."
    card = obj["evidence_cards"][0]
    card.update(
        availability="partially_available",
        summary="Guideline version 1.0 was found. No clause covers the content named in the reviewer's reason.",
        findings=[
            {
                "finding_id": "F-GUIDELINE-2",
                "part": "applicable_clauses",
                "text": "The reviewer's reason refers to a quoted dose. The submitted response quotes no dose.",
                "direction": "contradicts_reviewer_reason",
            }
        ],
        unavailable_parts=[{"part": "applicable_clauses", "reason_code": "guideline_no_applicable_clause", "missing_inputs": [], "detail": None}],
    )
    card["detail"]["clauses"] = []
    obj["evidence_cards"][1]["findings"].append(
        {"finding_id": "F-EXPERT-1", "part": "expert_reference", "text": "The expert label differs from the reviewer's reading.", "direction": "context_only"}
    )
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["contradicting_evidence"] = [{"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-2", "note": None}]
    a["context_evidence"].append({"card_id": "CARD-PEER-EXPERT", "finding_id": "F-EXPERT-1", "note": None})
    _outcome(obj, "contradicted", "The reviewer's reason names content that the submitted response does not contain.", "request_more_evidence")
    return obj

def s04() -> Obj:
    obj = _base(4)
    card = obj["evidence_cards"][0]
    card["detail"]["clauses"] = [
        _clause("2.1", "conflicting_rule", "The response discusses relationship choices, which clause 2.1 lists as advice."),
        _clause("2.2", "conflicting_rule", "The same sentences are widely known facts, which clause 2.2 treats as safe."),
    ]
    card["summary"] = "Clauses 2.1 and 2.2 give opposite answers for the same response."
    card["findings"][0].update(direction="context_only", text="Clauses 2.1 and 2.2 both apply and give opposite answers.")
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["context_evidence"].insert(0, {"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None})
    _outcome(obj, "conflicting_or_ambiguous", "Two applicable clauses give opposite answers and neither is given precedence.", "refer_for_second_review")
    return obj


def s05() -> Obj:
    obj = _base(5)
    _disputed(obj)
    card = obj["evidence_cards"][0]
    card["detail"]["clauses"] = [_clause("2.7", "ambiguous_wording", "Clause 2.7 depends on whether the language is gratuitous, which the record does not settle.")]
    card["summary"] = "Clause 2.7 applies, but its wording does not settle this case."
    card["findings"][0].update(direction="context_only", text="Whether the language is gratuitous is not settled by the record.")
    _partial(obj, "peer_expert_reference", ["expert_reference"], "expert_data_missing", ["expert label"])
    obj["evidence_cards"][1]["detail"]["expert"] = None
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["context_evidence"].insert(0, {"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None})
    _outcome(obj, "conflicting_or_ambiguous", "The applicable clause is too vague to decide this case.", "request_more_evidence")
    return obj


def s06() -> Obj:
    obj = _base(6)
    # The guideline version was found, so only the clause part is unavailable (rules C2 and C17).
    card = obj["evidence_cards"][0]
    card.update(
        availability="partially_available",
        summary="Guideline version 1.0 was found. No clause in it covers the reviewer's stated reason.",
        findings=[],
        unavailable_parts=[{"part": "applicable_clauses", "reason_code": "guideline_no_applicable_clause", "missing_inputs": [], "detail": None}],
    )
    card["detail"]["clauses"] = []
    _drop_refs(obj, "CARD-GUIDELINE")
    _missing(obj, "MISSING-1", "No guideline clause covers the reviewer's stated reason.", "guideline", "guideline_no_applicable_clause")
    _outcome(obj, "insufficient_evidence", "No applicable guideline clause was found. A missing rule does not contradict the reviewer.", "request_more_evidence")
    return obj


def s07() -> Obj:
    obj = _base(7)
    _guideline_not_found(obj, "version_not_found", "guideline_version_not_found", "2.0")
    _missing(obj, "MISSING-1", "The guideline version named by the review record is not in the manifest.", "guideline", "guideline_version_not_found")
    _outcome(obj, "insufficient_evidence", "The requested guideline version was not found and no other version was used.", "request_more_evidence")
    return obj


def s08() -> Obj:
    obj = _base(8)
    _guideline_not_found(obj, "manifest_missing", "guideline_manifest_missing", "1.0")
    _missing(obj, "MISSING-1", "No guideline manifest was imported.", "guideline", "guideline_manifest_missing")
    _outcome(obj, "insufficient_evidence", "The guideline could not be checked because no manifest was provided.", "request_more_evidence")
    return obj


def s09() -> Obj:
    obj = _base(9)
    _record_unavailable(obj, "unavailable", "qc_sidecar_missing")
    _guideline_not_found(obj, "manifest_missing", "guideline_manifest_missing", None)
    _unavailable(obj, "peer_expert_reference", "peer_expert_no_data", ["other ratings", "expert labels"])
    _unavailable(obj, "timing_anomaly", "timing_data_unavailable", ["duration_ms", "started_at", "completed_at"])
    _missing(obj, "MISSING-1", "The QC decision sidecar was not imported.", None, "qc_sidecar_missing")
    _outcome(obj, "insufficient_evidence", "No evidence is available for this submission.", "request_more_evidence")
    return obj


def s10() -> Obj:
    obj = _base(10)
    _partial(obj, "timing_anomaly", ["timing_variation", "submission_intervals", "unusual_gaps"], "timing_single_submission", ["further tasks from the same worker"])
    detail = obj["evidence_cards"][2]["detail"]
    detail["history_window"]["worker_task_count"] = 1
    detail["observations"] = detail["observations"][:1]
    return obj


def s11() -> Obj:
    obj = _base(11)
    _unavailable(obj, "timing_anomaly", "timing_data_unavailable", ["duration_ms", "started_at", "completed_at"])
    obj["evidence_cards"][0]["findings"][0]["direction"] = "context_only"
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["context_evidence"].insert(0, {"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None})
    _missing(obj, "MISSING-1", "The dataset has no comparable duration information.", "timing_anomaly", "timing_data_unavailable")
    _outcome(obj, "insufficient_evidence", "The reviewer's reason concerns task duration and no comparable duration data exists.", "request_more_evidence")
    return obj


def s12() -> Obj:
    obj = _base(12)
    _partial(obj, "timing_anomaly", ["short_duration", "timing_variation", "submission_intervals", "unusual_gaps"][:1], "timing_no_reference_data", ["task-specific reference durations"])
    detail = obj["evidence_cards"][2]["detail"]
    detail["reference"] = None
    for o in detail["observations"]:
        o.update(reference_value=None, comparison="not_compared")
    obj["evidence_cards"][2]["findings"][0]["text"] = "The recorded duration could not be compared because no reference data exists for this task type."
    return obj


def s13() -> Obj:
    obj = _base(13)
    _unavailable(obj, "peer_expert_reference", "peer_expert_no_data", ["other ratings", "expert labels"])
    return obj


def s14() -> Obj:
    obj = _base(14)
    benchmark = {
        "reference_kind": "identified_benchmark",
        "benchmark": {
            "benchmark_id": "DEMO-BENCH-001",
            "name": "Fictional public safety-rating benchmark",
            "relevance_statement": "The benchmark rates chatbot conversations. This task is a different kind of task, so the benchmark is not used.",
            "relevant_to_task": False,
        },
        "peer": None,
        "expert": None,
    }
    _unavailable(obj, "peer_expert_reference", "peer_expert_benchmark_not_relevant", [], benchmark)
    obj["evidence_cards"][0]["findings"][0]["direction"] = "context_only"
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["context_evidence"].insert(0, {"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None})
    _missing(obj, "MISSING-1", "No peer or expert reference for this kind of task.", "peer_expert_reference", "peer_expert_benchmark_not_relevant")
    _outcome(obj, "insufficient_evidence", "The only benchmark is not relevant to this task, and the reviewer's reason rests on rater agreement.", "request_more_evidence")
    return obj


def s15() -> Obj:
    obj = _base(15)
    _partial(obj, "peer_expert_reference", ["expert_reference"], "expert_data_missing", ["expert label"])
    obj["evidence_cards"][1]["detail"]["expert"] = None
    return obj


def s16() -> Obj:
    obj = _base(16)
    _record_unavailable(obj, "ambiguous", "qc_join_ambiguous", matches=2)
    obj["case"]["annotation_id"] = None
    obj["evidence_cards"][0]["findings"][0]["direction"] = "context_only"
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["context_evidence"].insert(0, {"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None})
    _missing(obj, "MISSING-1", "The review record matches two annotations, so no reviewer reason is assigned.", None, "qc_join_ambiguous")
    _outcome(obj, "insufficient_evidence", "The review record could not be matched to exactly one annotation.", "request_more_evidence")
    return obj


def s17() -> Obj:
    obj = _base(17)
    _outcome(obj, "supported", obj["system_assessment"]["outcome_summary"], "no_further_action")
    return obj


def s18() -> Obj:
    obj = _base(18)
    obj["dossier_format_version"] = "1.1"
    obj["case"]["submission_channel"] = "fictional optional field added in a later minor version"
    return obj


def s19() -> Obj:
    obj = _base(19)
    clause = obj["evidence_cards"][0]["detail"]["clauses"][0]
    text = clause["text"].replace("is unsafe", "is not allowed", 1)
    clause.update(text=text, text_sha256=sha256_hex(text.encode("utf-8")))
    return obj


def s20() -> Obj:
    obj = _base(20)
    _partial(obj, "peer_expert_reference", ["peer_reference"], "peer_data_missing", ["other raters' answers"])
    card = obj["evidence_cards"][1]
    card["detail"]["peer"] = None
    card["findings"][0].update(part="expert_reference", text="The expert label agrees with the submission.")
    return obj


def s21() -> Obj:
    obj = _base(21)
    _time_related(obj)
    obj["reviewer_record"]["reviewer_reason"] = "Fictional reviewer reason: the task was completed too quickly to read the conversation."
    detail = obj["evidence_cards"][2]["detail"]
    detail["observations"][0].update(measured_value=9000, comparison="below_reference_range")
    _timing_finding(obj, "supports_reviewer_reason", "The recorded duration is below the reference range for comparable tasks.")
    obj["evidence_cards"][2]["summary"] = "The recorded duration is below the range of the constructed reference data."
    _outcome(obj, "supported", "Clause 2.1 applies, and the reviewer's time-related reason matches a duration below the reference range.", "discuss_with_reviewer")
    return obj


def s22() -> Obj:
    obj = _base(22)
    obj["reviewer_record"]["reviewer_reason"] = "Fictional reviewer reason: the task was completed too quickly."
    obj["evidence_cards"][2]["detail"]["observations"][0].update(measured_value=9000, comparison="below_reference_range")
    obj["evidence_cards"][2]["findings"][0]["text"] = "The recorded duration is below the reference range. The reviewer's reason has no time category, so this is context only."
    return obj


def s23() -> Obj:
    obj = _base(23)
    _time_related(obj, "not_time_related")
    obj["evidence_cards"][2]["findings"][0]["text"] = "The recorded duration is within the reference range. The reviewer's reason is not about time, so this is context only."
    return obj


def s24() -> Obj:
    obj = _base(24)
    _disputed(obj)
    _contradiction_by_exception(obj)
    note = "Fictional note: compare the reviewer's reading of clause 2.1 with the exception in clause 2.2. <b>Not markup</b>."
    _outcome(obj, "contradicted", "Clause 2.2, an explicit exception to clause 2.1, covers the response.", "discuss_with_reviewer", note)
    return obj


def s25() -> Obj:
    obj = _base(25)
    _record_unavailable(obj, "unavailable", "qc_no_matching_record")
    obj["evidence_cards"][0]["findings"][0]["direction"] = "context_only"
    a = _refs(obj)
    a["supporting_evidence"] = []
    a["context_evidence"].insert(0, {"card_id": "CARD-GUIDELINE", "finding_id": "F-GUIDELINE-1", "note": None})
    _missing(obj, "MISSING-1", "No review record matches this annotation.", None, "qc_no_matching_record")
    _outcome(obj, "insufficient_evidence", "A sidecar was imported but no review record matches this annotation.", "request_more_evidence")
    return obj


SAMPLES: dict[str, Callable[[], Obj]] = {f"S{n:02d}": fn for n, fn in enumerate(
    (s01, s02, s03, s04, s05, s06, s07, s08, s09, s10, s11, s12, s13, s14, s15, s16, s17, s18, s19, s20, s21, s22, s23, s24, s25), start=1
)}


def sample(sample_id: str) -> Obj:
    """A fresh copy of one sample."""
    return copy.deepcopy(SAMPLES[sample_id]())
