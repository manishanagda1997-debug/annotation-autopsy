"""Constructed Stage 6 review records. Every person, QC name and reference is synthetic."""

from __future__ import annotations

from annotation_autopsy.watch.formats import EvidenceFeedback, OutcomeRecord, RuleChange, RuleDecline, RuleProposal, RuleReversal

T = "2026-12-04T10:00:00Z"
PROJECT, PROPOSER, APPROVER, QC1, QC2 = "1" * 64, "2" * 64, "3" * 64, "4" * 64, "5" * 64
QC_NAMES = {QC1: "Synthetic Reviewer One", QC2: "Synthetic Reviewer Two"}


def h(n: int, prefix: str = "a") -> str:
    return (prefix + f"{n:x}").rjust(64, "0")[-64:]


def outcome(n: int, value: str, case: int = 1, reason: str | None = "Synthetic reason.", correction_of: str | None = None,
            role: str = "qc_member", person: str = QC1) -> OutcomeRecord:
    return OutcomeRecord(format_id="annotation-autopsy-watch-flag-outcome", format_version="1.0", outcome_ref=h(n, "b"),
                         investigation_case_ref=h(case, "c"), flag_ref=h(case, "f"), outcome=value, person_role=role,
                         person_ref=person, recorded_at=T, written_reason=reason, correction_of_ref=correction_of)


def feedback(n: int, case: int, qc: str = QC1, signal: str = "T1", evidence: int | None = None, task: str = "safety_rating",
             case_type: str = "accurate_event_legitimate_explanation", reason: str = "task_design") -> EvidenceFeedback:
    return EvidenceFeedback(format_id="annotation-autopsy-watch-evidence-feedback", format_version="1.0",
                            feedback_ref=h(n, "d"), investigation_case_ref=h(case, "c"), evidence_ref=h(evidence or n, "e"),
                            flag_ref=None, signal_code=signal, project_ref=PROJECT, task_type=task, case_type=case_type,
                            reason_category=reason, optional_note=None, qc_member_ref=qc, qc_member_name=QC_NAMES[qc],
                            recorded_at=T)


def check_entry() -> dict:
    return {"rule_versions": ["rules-v1", "rules-v2"], "evidence_set_ref": h(9, "9"), "result": "Synthetic result.",
            "checked_at": T}


def proposal(n: int = 1, *, refs: list[str] | None = None, cases: int = 5, members: int = 2, signal: str = "T1",
             entries: bool = True, kind: str = "add_exception") -> RuleProposal:
    return RuleProposal(format_id="annotation-autopsy-watch-rule-proposal", format_version="1.0", proposal_ref=h(n, "aa"),
                        state="proposed", change_kind=kind, signal_code=signal, project_ref=PROJECT, task_type="safety_rating",
                        proposed_scope="project-task", reason="Synthetic reason.", proposer_ref=PROPOSER, recorded_at=T,
                        supporting_feedback_refs=refs or [h(i, "d") for i in range(1, 6)], distinct_case_count=cases,
                        distinct_qc_member_count=members, previous_rule_version="rules-v1", proposed_rule_version="rules-v2",
                        simulated_check_entry=check_entry() if entries else None,
                        fresh_evidence_entry=check_entry() if entries else None, effective_date=T)


def change(n: int = 1, proposal_n: int = 1, approver: str = APPROVER, kind: str = "add_exception", signal: str = "T1") -> RuleChange:
    return RuleChange(format_id="annotation-autopsy-watch-rule-change", format_version="1.0", change_ref=h(n, "ab"),
                      proposal_ref=h(proposal_n, "aa"), change_kind=kind, signal_code=signal, project_ref=PROJECT,
                      task_type="safety_rating", previous_rule_version="rules-v1", new_rule_version="rules-v2",
                      approver_ref=approver, approved_at=T, effective_date=T)


def decline(n: int = 1, proposal_n: int = 1) -> RuleDecline:
    return RuleDecline(format_id="annotation-autopsy-watch-rule-decline", format_version="1.0", decline_ref=h(n, "ac"),
                       proposal_ref=h(proposal_n, "aa"), decider_ref=APPROVER, decided_at=T, reason="Synthetic reason.")


def reversal(n: int = 1, change_n: int = 1) -> RuleReversal:
    return RuleReversal(format_id="annotation-autopsy-watch-rule-reversal", format_version="1.0", reversal_ref=h(n, "ad"),
                        change_ref=h(change_n, "ab"), reason="Synthetic reason.", author_ref=APPROVER, recorded_at=T,
                        new_rule_version="rules-v3")
