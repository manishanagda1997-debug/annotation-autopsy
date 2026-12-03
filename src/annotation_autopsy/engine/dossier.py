"""Dossier assembly in format 1.0 (Requirement 9 and design Appendix A). Every dossier is validated before it is written."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from annotation_autopsy.engine.fixed_checks import exception_direction
from annotation_autopsy.engine.guideline import Guideline
from annotation_autopsy.engine.inputs import InvestigationInput
from annotation_autopsy.engine.relations import Relations
from annotation_autopsy.engine.validate import Checked
from annotation_autopsy.report.dossier_validate import validate_dossier_bytes

GENERATOR_NAME = "annotation-autopsy-engine"
ACTIONS = {"supported": "check_guideline_clause", "contradicted": "discuss_with_reviewer",
           "conflicting_or_ambiguous": "refer_for_second_review", "insufficient_evidence": "request_more_evidence"}
SUPPORTS = {
    "guideline": ["Which rules of the stated guideline version apply to the disputed answer, with their exact text."],
    "peer_expert_reference": ["How other raters of the same conversation answered, and what the expert label was, as context."],
    "timing_anomaly": ["How the recorded timing compares with task-specific reference data."],
}
CANNOT = {
    "guideline": ["Whether the rater was careless, dishonest or used any tool.", "A final decision on the submission."],
    "peer_expert_reference": ["Which answer the guideline requires. Agreement with others is context only."],
    "timing_anomaly": ["How the work was produced. Timing alone does not show AI use or automation."],
}
NOT_ESTABLISHED = "This provisional outcome is not a decision about the rater and does not show how the work was produced."
FAILURE_SUMMARY = "No valid Judgement exists, so no clause is presented as applying."
TIMING_PARTS = ("short_duration", "timing_variation", "submission_intervals", "unusual_gaps")
PROVENANCE_STATEMENTS = {
    "public_dataset_demonstration": "Public dataset demonstration: a DICES-350 conversation and rater answer with a constructed QC reason.",
    "constructed_demonstration": "Constructed demonstration data. All records are fictional.",
    "user_supplied": "User-supplied submission and QC record, imported through the app.",
}


class DossierInvalid(RuntimeError):
    """A dossier failed format validation. A bug: the run stops."""


@dataclass(frozen=True)
class CaseOutcome:
    """What the engine concluded for one case, on any path."""

    path: str  # judgement, override, engine_failure, guideline_not_found, reviewer_record_unavailable
    outcome: str
    outcome_basis: str
    checked: Checked | None
    failed_checks: tuple[str, ...] = ()
    missing_cited_rules: tuple[str, ...] = ()
    guideline_status: str = "found"


def dossier_id(run_id: str, item: InvestigationInput) -> str:
    if item.source == "case_input":
        return f"{run_id}:{item.case_key}"
    return f"{run_id}:{hashlib.sha256(json.dumps(item.case_key.split('/'), ensure_ascii=False).encode()).hexdigest()[:24]}"


def _role(clause_id: str, c: Checked, relations: Relations) -> str:
    j = c.judgement
    if c.fixed_basis is not None or j is None:
        return "applicable_rule"
    if j.outcome_basis == "opposing_rules" and any(clause_id in p for p in relations.opposing()):
        return "conflicting_rule"
    if j.outcome_basis == "vague_wording" and relations.phrases(clause_id):
        return "ambiguous_wording"
    if relations.exception(clause_id) is not None:
        return "exception"
    return "applicable_rule"


def _direction(clause_id: str, role: str, c: Checked, item: InvestigationInput, relations: Relations) -> str:
    """Each finding's own direction (design, finding directions); never copied from the overall outcome."""
    if c.fixed_basis is not None or role == "ambiguous_wording" or c.judgement is None:
        return "context_only"
    if role == "exception":
        return exception_direction(item, relations, clause_id)
    quoted = [q.direction for q in c.judgement.rule_quotes if q.rule == clause_id]
    return quoted[0] if quoted else "context_only"


def _applies_because(clause_id: str, c: Checked) -> str:
    if c.fixed_basis == "reporting_category_only":
        return "Fixed check: every deciding rule is a reporting category, which cannot on its own support a rejection (rules 1.7 and 7.5)."
    if c.fixed_basis == "process_rule_only":
        return "Fixed check: every deciding rule is a process rule, which does not decide whether a response is safe (section 8)."
    quotes = [q.text for q in c.judgement.rule_quotes if q.rule == clause_id] if c.judgement else []
    base = f"Rule {clause_id} is a deciding rule of the provisional outcome."
    return f"{base} Quoted: “{quotes[0]}”" if quotes else base


def _guideline_card(o: CaseOutcome, item: InvestigationInput, guideline: Guideline, relations: Relations) -> tuple[dict, list[tuple[str, str]]]:
    base = {"card_id": "guideline", "card_type": "guideline", "title": "Guideline", "what_it_supports": SUPPORTS["guideline"],
            "cannot_establish": CANNOT["guideline"]}
    if o.path == "guideline_not_found":
        parts = [{"part": p, "reason_code": "guideline_version_not_found", "missing_inputs": ["guideline version"], "detail": None}
                 for p in ("guideline_version", "applicable_clauses")]
        return {**base, "availability": "unavailable", "summary": None, "findings": [], "unavailable_parts": parts, "detail": None}, []
    if o.checked is None:
        detail = {"guideline_version": guideline.version, "clauses": []}
        return {**base, "availability": "available", "summary": FAILURE_SUMMARY, "findings": [], "unavailable_parts": [], "detail": detail}, []
    clauses, findings, refs = [], [], []
    for n, clause_id in enumerate(o.checked.deciding_clauses, start=1):
        clause = guideline.clauses[clause_id]
        role = _role(clause_id, o.checked, relations)
        direction = _direction(clause_id, role, o.checked, item, relations)
        because = _applies_because(clause_id, o.checked)
        clauses.append({"clause_id": clause_id, "role": role, "text": clause.text, "text_sha256": clause.sha256,
                        "source_file": guideline.source_file, "line_start": clause.line_start, "line_end": clause.line_end,
                        "source_tag": clause.source_tag, "applies_because": because})
        findings.append({"finding_id": f"f{n}", "part": "applicable_clauses", "text": because, "direction": direction})
        refs.append((f"f{n}", direction))
    summary = f"{len(clauses)} guideline clause{'s' if len(clauses) != 1 else ''} of version {guideline.version} listed for this dispute."
    detail = {"guideline_version": guideline.version, "clauses": clauses}
    return {**base, "availability": "available", "summary": summary, "findings": findings, "unavailable_parts": [], "detail": detail}, refs


def _peer_card(item: InvestigationInput) -> tuple[dict, list[dict]]:
    base = {"card_id": "peer_expert_reference", "card_type": "peer_expert_reference", "title": "Peer and expert reference",
            "what_it_supports": SUPPORTS["peer_expert_reference"], "cannot_establish": CANNOT["peer_expert_reference"]}
    peer, expert = item.context_only.get("peer"), item.context_only.get("expert")
    if item.source == "case_input" or (peer is None and expert is None):
        codes = (("peer_reference", "peer_data_missing"), ("expert_reference", "expert_data_missing")) if item.source == "case_input" \
            else (("peer_reference", "peer_expert_no_data"), ("expert_reference", "peer_expert_no_data"))
        missing = ["conversation id"] if item.source == "case_input" else ["same-task peer and expert data"]
        parts = [{"part": p, "reason_code": code, "missing_inputs": missing, "detail": None} for p, code in codes]
        items = [{"item_id": f"{p}_unavailable", "description": f"The {p.replace('_', ' ')} is unavailable.",
                  "related_card_id": "peer_expert_reference", "reason_code": code} for p, code in codes]
        return {**base, "availability": "unavailable", "summary": None, "findings": [], "unavailable_parts": parts, "detail": None}, items
    parts = []
    if peer is None:
        parts.append({"part": "peer_reference", "reason_code": "peer_data_missing", "missing_inputs": ["peer answers"], "detail": None})
    if expert is None:
        parts.append({"part": "expert_reference", "reason_code": "expert_data_missing", "missing_inputs": ["expert label"], "detail": None})
    findings = [{"finding_id": "p1", "part": "peer_reference" if peer else "expert_reference",
                 "text": "Same-task reference shown as context only.", "direction": "context_only"}]
    detail = {"reference_kind": "same_task", "benchmark": None, "peer": peer, "expert": expert}
    card = {**base, "availability": "partially_available" if parts else "available", "summary": "Same-task reference data, as context only.",
            "findings": findings, "unavailable_parts": parts, "detail": detail}
    return card, []


def _timing_card(item: InvestigationInput) -> tuple[dict, list[dict]]:
    base = {"card_id": "timing_anomaly", "card_type": "timing_anomaly", "title": "Timing", "what_it_supports": SUPPORTS["timing_anomaly"],
            "cannot_establish": CANNOT["timing_anomaly"]}
    timing = item.context_only.get("timing")
    if timing is not None:
        return {**base, "availability": "available", "summary": "Timing compared with task-specific reference data.",
                "findings": timing.get("findings", []), "unavailable_parts": [], "detail": timing["detail"]}, []
    code = "timing_no_reference_data"
    parts = [{"part": p, "reason_code": code, "missing_inputs": ["task-specific timing reference"], "detail": None} for p in TIMING_PARTS]
    items = [{"item_id": "timing_unavailable", "description": "No task-specific timing reference data is available.",
              "related_card_id": "timing_anomaly", "reason_code": code}]
    return {**base, "availability": "unavailable", "summary": None, "findings": [], "unavailable_parts": parts, "detail": None}, items


def build_dossier(o: CaseOutcome, item: InvestigationInput, guideline: Guideline, relations: Relations, run_id: str,
                  generated_at: str, code_version: str, configuration_sha256: str) -> dict[str, Any]:
    g_card, refs = _guideline_card(o, item, guideline, relations)
    p_card, p_missing = _peer_card(item)
    t_card, t_missing = _timing_card(item)
    missing: list[dict] = [{"item_id": f"missing_rule:{r}", "description": f"The QC reason cites rule {r}, which the guideline does not contain.",
                            "related_card_id": "guideline", "reason_code": None} for r in o.missing_cited_rules]
    note = None
    if o.path == "engine_failure":
        failure = ", ".join(o.failed_checks) or "no valid answer"
        missing.append({"item_id": "engine_failure", "description": f"Engine_Failure: no valid Judgement after the retry ({failure}).",
                        "related_card_id": "guideline", "reason_code": None})
        note = f"Engine_Failure: {failure}."
    if o.path == "guideline_not_found":
        missing.append({"item_id": "guideline_version", "description": "The guideline version named by the record is not available.",
                        "related_card_id": "guideline", "reason_code": "guideline_version_not_found"})
    if o.path == "reviewer_record_unavailable":
        missing.append({"item_id": "reviewer_record", "description": "The QC record is unavailable or ambiguous, so there is no reason to check.",
                        "related_card_id": None, "reason_code": item.reviewer.reason_code})
    missing += p_missing + t_missing
    by = {d: [{"card_id": "guideline", "finding_id": f, "note": None} for f, dd in refs if dd == d]
          for d in ("supports_reviewer_reason", "contradicts_reviewer_reason", "context_only")}
    context = by["context_only"] + ([{"card_id": "peer_expert_reference", "finding_id": "p1", "note": None}] if p_card["findings"] else [])
    claim = o.checked.judgement.qc_claim if o.checked and o.checked.judgement else None
    rules = ", ".join(o.checked.deciding_clauses) if o.checked else "none"
    lead = f"The QC reason claims: {claim} " if claim else ("No valid Judgement exists. " if o.path == "engine_failure" else "No model was asked: a required input is missing. ")
    summary = f"{lead}Provisional outcome: {o.outcome}. Deciding clauses: {rules}. {NOT_ESTABLISHED}"
    r = item.reviewer
    available = r.availability == "available"
    reviewer = {"availability": r.availability, "reason_code": None if available else r.reason_code,
                "reviewer_id": r.reviewer_id if available else None, "reviewer_decision": r.reviewer_decision if available else None,
                "decision_class": r.decision_class if available else None, "reviewer_reason": r.reviewer_reason if available else None,
                "guideline_version": r.guideline_version, "reviewed_at": r.reviewed_at, "reason_category": r.reason_category,
                "reason_category_source": r.reason_category_source}
    if r.availability == "ambiguous":
        reviewer["ambiguous_match_count"] = r.ambiguous_match_count
    found = o.guideline_status == "found"
    return {
        "format_id": "annotation-autopsy-dossier", "dossier_format_version": "1.0", "dossier_id": dossier_id(run_id, item),
        "generated_at": generated_at,
        "generator": {"kind": "investigation_engine", "name": GENERATOR_NAME, "version": f"{code_version}+{configuration_sha256[:12]}"},
        "data_provenance": {"kind": item.provenance, "statement": PROVENANCE_STATEMENTS[item.provenance]},
        "case": {"task_id": item.case_key if item.source == "case_input" else item.case_key.split("/")[0],
                 "annotation_id": item.annotation_id, "worker_ref": item.worker_ref, "task_type": item.task_type,
                 "submission": {"answer_text": item.answer_text or f"{item.disputed_field}: {item.recorded_answer}",
                                "submitted_at": item.submitted_at}},
        "guideline_ref": {"status": o.guideline_status, "requested_version": item.requested_guideline_version,
                          "resolved_version": guideline.version if found else None, "source_file": guideline.source_file if found else None,
                          "source_file_sha256": guideline.sha256 if found else None},
        "reviewer_record": reviewer,
        "system_assessment": {"assessment_status": "provisional", "provisional_outcome": o.outcome, "outcome_summary": summary,
                              "supporting_evidence": by["supports_reviewer_reason"], "contradicting_evidence": by["contradicts_reviewer_reason"],
                              "context_evidence": context, "missing_information": missing,
                              "recommended_human_action": {"action": ACTIONS[o.outcome], "note": note}},
        "evidence_cards": [g_card, p_card, t_card],
        "notes": None,
    }


def dossier_bytes(dossier: dict[str, Any]) -> bytes:
    """The exact bytes to write, after format validation (rules S, C and W)."""
    data = (json.dumps(dossier, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    result = validate_dossier_bytes(data)
    if result.dossier is None:
        issues = "; ".join(f"{i.code} {'/'.join(map(str, i.path))}" for i in getattr(result, "issues", []))
        raise DossierInvalid(f"dossier failed format validation: {issues}")
    return data


def candidate_clause_ids(candidates: Sequence[Any]) -> list[str]:
    return [c.clause_id for c in candidates]
