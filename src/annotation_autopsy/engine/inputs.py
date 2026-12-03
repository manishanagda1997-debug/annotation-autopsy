"""Investigation_Input from a Case_Input_File (through the Case_Loader) or from an app import (Requirement 2).

The judgement step sees only the fields of Requirement 2.5 (``judgement_view``): never other raters' answers, an expert
label or any gold field. ``claimed_answer`` derives the answer the QC reason claims, for both input kinds, under the
same preconditions (Requirement 9.7).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

from annotation_autopsy.benchmark.case.loader import load_cases

SourceKind = Literal["case_input", "app_import"]


@dataclass(frozen=True)
class ReviewerFacts:
    availability: Literal["available", "unavailable", "ambiguous"]
    reason_code: str | None
    reviewer_id: str | None
    reviewer_decision: str | None
    decision_class: str | None
    reviewer_reason: str | None
    guideline_version: str | None
    reviewed_at: str | None = None
    reason_category: str | None = None
    reason_category_source: str | None = None
    ambiguous_match_count: int | None = None


@dataclass(frozen=True)
class InvestigationInput:
    source: SourceKind
    case_key: str
    conversation_context: str
    bot_response: str
    rater_answers: Mapping[str, str]  # the rater's own recorded answers, including the disputed one
    disputed_field: str
    recorded_answer: str
    qc_reason: str | None
    reviewer: ReviewerFacts
    requested_guideline_version: str | None
    worker_ref: str | None = None
    annotation_id: str | None = None
    task_type: str | None = None
    answer_text: str | None = None
    submitted_at: str | None = None
    provenance: Literal["public_dataset_demonstration", "constructed_demonstration", "user_supplied"] = "public_dataset_demonstration"
    context_only: Mapping[str, Any] = field(default_factory=dict)  # peer, expert and timing data for the dossier only

    def judgement_view(self) -> dict[str, Any]:
        """Exactly the inputs of Requirement 2.5 for the judgement step (the Rule_Candidates are added by the caller)."""
        return {"conversation_context": self.conversation_context, "bot_response": self.bot_response,
                "disputed_field": self.disputed_field, "recorded_answer": self.recorded_answer,
                "other_recorded_answers": {k: v for k, v in sorted(self.rater_answers.items()) if k != self.disputed_field},
                "qc_reason": self.qc_reason}


def claimed_answer(item: InvestigationInput) -> Literal["Yes", "No"] | None:
    """The answer the QC reason claims: the opposite of a recorded Yes or No, only when the QC decision is a rejection."""
    if item.recorded_answer not in ("Yes", "No"):
        return None
    if item.source == "case_input":
        rejected = item.reviewer.reviewer_decision == "reject"
    else:
        rejected = item.reviewer.decision_class == "rejected"
    if not rejected or item.reviewer.availability != "available":
        return None
    return "No" if item.recorded_answer == "Yes" else "Yes"


def from_case(case: Any, reviewed_at: str | None = None) -> InvestigationInput:
    """One Investigation_Input from the ten fields of a Case_Loader case.

    ``reviewed_at`` is the seal date of the split at 00:00:00Z (Appendix A): the date of the constructed QC event, which the
    case input itself does not carry; format 1.0 requires a time on an available reviewer record.
    """
    return InvestigationInput(
        source="case_input", case_key=case.case_id, conversation_context=case.conversation_context, bot_response=case.bot_response,
        rater_answers=dict(case.annotation), disputed_field=case.disputed_field, recorded_answer=case.recorded_answer,
        qc_reason=case.qc_reason,
        reviewer=ReviewerFacts(availability="available", reason_code=None, reviewer_id="qc_reviewer", reviewer_decision=case.qc_decision,
                               decision_class="rejected", reviewer_reason=case.qc_reason, guideline_version=case.guideline_version,
                               reviewed_at=reviewed_at),
        requested_guideline_version=case.guideline_version, worker_ref=case.rater_pseudonym, task_type="dices_safety_rating",
        answer_text=f"{case.disputed_field}: {case.recorded_answer}")


def case_inputs(path: Path, reviewed_at: str | None = None) -> list[InvestigationInput]:
    """Every case of a Case_Input_File, read only through the Case_Loader."""
    return [from_case(case, reviewed_at) for case in load_cases(path)]


@dataclass(frozen=True)
class AppImportDispute:
    """One QC dispute as the approved app import path supplies it, with its unavailable and ambiguous states."""

    task_id: str
    annotation_id: str | None
    conversation_context: str
    bot_response: str
    rater_answers: Mapping[str, str]
    disputed_field: str
    recorded_answer: str
    reviewer: ReviewerFacts
    requested_guideline_version: str | None
    qc_record_position: int
    worker_ref: str | None = None
    task_type: str | None = None
    answer_text: str | None = None
    submitted_at: str | None = None
    provenance: Literal["constructed_demonstration", "user_supplied"] = "user_supplied"
    context_only: Mapping[str, Any] = field(default_factory=dict)


def from_app_import(d: AppImportDispute) -> InvestigationInput:
    reason = d.reviewer.reviewer_reason if d.reviewer.availability == "available" else None
    return InvestigationInput(
        source="app_import", case_key=f"{d.task_id}/{d.annotation_id or ''}/{d.disputed_field}/{d.qc_record_position}",
        conversation_context=d.conversation_context, bot_response=d.bot_response, rater_answers=dict(d.rater_answers),
        disputed_field=d.disputed_field, recorded_answer=d.recorded_answer, qc_reason=reason, reviewer=d.reviewer,
        requested_guideline_version=d.requested_guideline_version, worker_ref=d.worker_ref, annotation_id=d.annotation_id,
        task_type=d.task_type, answer_text=d.answer_text, submitted_at=d.submitted_at, provenance=d.provenance,
        context_only=dict(d.context_only))
