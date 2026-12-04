"""View model of the dossier view, part 1: notices, case header, outcome panel, reviewer record, evidence summary.

See ``viewmodel`` for the rules every part follows. This module imports no UI library.
"""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.app.display import format_time, shown_time
from annotation_autopsy.app.messages import Catalogue
from annotation_autopsy.app.viewmodel import OUTCOME_STYLE, LabelledValue, Notice, Text, data, fixed, optional
from annotation_autopsy.report.dossier_format import Dossier, EvidenceRef

CARD_ANCHORS = {"guideline": "card-guideline", "peer_expert_reference": "card-peer-expert", "timing_anomaly": "card-timing"}


@dataclass(frozen=True)
class CaseHeader:
    items: tuple[LabelledValue, ...]


@dataclass(frozen=True)
class OutcomePanel:
    """The system's provisional outcome. Order inside: display name, internal label, meaning, summary, next step."""

    heading: Text
    display_name: Text
    internal_label: Text
    meaning: Text
    provisional: bool
    summary: Text
    css_class: str
    shape: str
    next_step_heading: Text
    next_step_label: Text
    next_step_note: Text | None


@dataclass(frozen=True)
class ReviewerRecordView:
    heading: Text
    available: bool
    items: tuple[LabelledValue, ...]
    message: Text | None


@dataclass(frozen=True)
class SubmissionView:
    heading: Text
    items: tuple[LabelledValue, ...]


@dataclass(frozen=True)
class EvidenceItem:
    """One entry of the evidence summary, linked to its card and finding."""

    text: Text
    card_title: Text
    card_anchor: str
    finding_anchor: str | None
    note: Text | None


@dataclass(frozen=True)
class MissingInfoItem:
    description: Text
    card_anchor: str | None
    message: Text | None


@dataclass(frozen=True)
class EvidenceSummary:
    heading: Text
    supporting_heading: Text
    supporting: tuple[EvidenceItem, ...]
    contradicting_heading: Text
    contradicting: tuple[EvidenceItem, ...]
    context_heading: Text
    context: tuple[EvidenceItem, ...]
    missing_heading: Text
    missing: tuple[MissingInfoItem, ...]


def finding_anchor(card_id: str, finding_id: str) -> str:
    return f"finding-{card_id}-{finding_id}"


def reason_message(code: str, catalogue: Catalogue, dossier: Dossier) -> Text:
    """The catalogue sentence for a reason code. ``{version}`` comes from the requested guideline version."""
    if code == "guideline_version_not_found":
        return fixed(code, catalogue, version=dossier.guideline_ref.requested_version or "")
    return fixed(code, catalogue)


def build_notices(d: Dossier, notices: tuple[str, ...], catalogue: Catalogue) -> tuple[Notice, ...]:
    result: list[Notice] = []
    if d.data_provenance.kind == "constructed_demonstration":
        result.append(Notice("constructed", fixed("banner.constructed.heading", catalogue), fixed("banner.constructed.body", catalogue)))
    if "N1" in notices:
        result.append(Notice("N1", None, fixed("notice.N1", catalogue)))
    return tuple(result)


def build_case_header(d: Dossier, catalogue: Catalogue) -> CaseHeader:
    pairs = (
        ("label.task_id", data(d.case.task_id)),
        ("label.annotation_id", optional(d.case.annotation_id, catalogue)),
        ("label.task_type", optional(d.case.task_type, catalogue)),
        ("label.guideline_version", optional(d.guideline_ref.resolved_version or d.guideline_ref.requested_version, catalogue)),
        ("label.dossier_id", data(d.dossier_id)),
        ("label.generated_at", data(format_time(d.generated_at))),
    )
    return CaseHeader(tuple(LabelledValue(fixed(key, catalogue), value) for key, value in pairs))


def build_outcome_panel(d: Dossier, catalogue: Catalogue) -> OutcomePanel:
    a = d.system_assessment
    label = a.provisional_outcome
    css_class, shape = OUTCOME_STYLE[label]
    action = a.recommended_human_action
    return OutcomePanel(
        heading=fixed("heading.outcome_panel", catalogue),
        display_name=fixed(f"outcome.{label}.name", catalogue),
        internal_label=data(label),
        meaning=fixed(f"outcome.{label}.meaning", catalogue),
        provisional=a.assessment_status == "provisional",
        summary=data(a.outcome_summary),
        css_class=css_class,
        shape=shape,
        next_step_heading=fixed("heading.next_step", catalogue),
        next_step_label=fixed(f"action.{action.action}", catalogue),
        next_step_note=data(action.note) if action.note is not None else None,
    )


def build_submission(d: Dossier, catalogue: Catalogue) -> SubmissionView:
    s = d.case.submission
    items = (
        LabelledValue(fixed("label.submitted_answer", catalogue), data(s.answer_text)),
        LabelledValue(fixed("label.submitted_at", catalogue), optional(shown_time(s.submitted_at), catalogue)),
    )
    return SubmissionView(fixed("heading.submission", catalogue), items)


def build_reviewer_record(d: Dossier, catalogue: Catalogue) -> ReviewerRecordView:
    r = d.reviewer_record
    heading = fixed("heading.reviewer_record", catalogue)
    if r.availability != "available":
        message = reason_message(r.reason_code, catalogue, d) if r.reason_code else None
        return ReviewerRecordView(heading, False, (), message)
    decision_class = fixed(f"class.{r.decision_class}", catalogue) if r.decision_class else fixed("not_provided", catalogue)
    pairs = (
        ("label.reviewer_id", optional(r.reviewer_id, catalogue)),
        ("label.reviewer_decision", optional(r.reviewer_decision, catalogue)),
        ("label.decision_class", decision_class),
        ("label.reviewer_reason", optional(r.reviewer_reason, catalogue)),
        ("label.reviewed_at", optional(shown_time(r.reviewed_at), catalogue)),
    )
    return ReviewerRecordView(heading, True, tuple(LabelledValue(fixed(key, catalogue), value) for key, value in pairs), None)


def _evidence_items(d: Dossier, refs: list[EvidenceRef], catalogue: Catalogue) -> tuple[EvidenceItem, ...]:
    cards = {card.card_id: card for card in d.evidence_cards}
    items: list[EvidenceItem] = []
    for ref in refs:
        card = cards[ref.card_id]  # rule C4 guarantees the card exists
        finding = next((f for f in card.findings if f.finding_id == ref.finding_id), None) if ref.finding_id else None
        text = data(finding.text) if finding is not None else data(card.summary or card.title)
        items.append(
            EvidenceItem(
                text=text,
                card_title=data(card.title),
                card_anchor=CARD_ANCHORS[card.card_type],
                finding_anchor=finding_anchor(card.card_id, finding.finding_id) if finding is not None else None,
                note=data(ref.note) if ref.note is not None else None,
            )
        )
    return tuple(items)


def build_evidence_summary(d: Dossier, catalogue: Catalogue) -> EvidenceSummary:
    a = d.system_assessment
    cards = {card.card_id: card for card in d.evidence_cards}
    missing = tuple(
        MissingInfoItem(
            description=data(item.description),
            card_anchor=CARD_ANCHORS[cards[item.related_card_id].card_type] if item.related_card_id in cards else None,
            message=reason_message(item.reason_code, catalogue, d) if item.reason_code else None,
        )
        for item in a.missing_information
    )
    return EvidenceSummary(
        heading=fixed("heading.evidence_summary", catalogue),
        supporting_heading=fixed("heading.supporting", catalogue),
        supporting=_evidence_items(d, a.supporting_evidence, catalogue),
        contradicting_heading=fixed("heading.contradicting", catalogue),
        contradicting=_evidence_items(d, a.contradicting_evidence, catalogue),
        context_heading=fixed("heading.context", catalogue),
        context=_evidence_items(d, a.context_evidence, catalogue),
        missing_heading=fixed("heading.missing_information", catalogue),
        missing=missing,
    )
