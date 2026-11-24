"""View model of the human decision panel (design 5.7 and 6). This module imports no UI library."""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.app.decision_summary import DecisionRecord, DecisionSummary
from annotation_autopsy.app.messages import Catalogue
from annotation_autopsy.app.viewmodel import LabelledValue, Text, data, fixed, optional


@dataclass(frozen=True)
class DecisionEntryView:
    decision_id: str
    decision: Text
    items: tuple[LabelledValue, ...]


@dataclass(frozen=True)
class NotApplyingView:
    decision_id: str
    file_name: str
    recorded_at: Text


@dataclass(frozen=True)
class InvalidView:
    file_name: str
    heading: Text
    reason: Text


@dataclass(frozen=True)
class HumanDecisionPanel:
    """A separate panel from the outcome panel. ``state`` is ``none``, ``current`` or ``ambiguous``."""

    heading: Text
    state: str
    empty_message: Text | None
    current: DecisionEntryView | None
    recorded_by_person: Text | None
    current_tied: tuple[DecisionEntryView, ...]
    ambiguous_message: Text | None
    ambiguous_tied: tuple[DecisionEntryView, ...]
    history_heading: Text
    history: tuple[DecisionEntryView, ...]
    not_applying_heading: Text
    not_applying_message: Text | None
    not_applying: tuple[NotApplyingView, ...]
    invalid: tuple[InvalidView, ...]
    record_action: Text


def _entry(record: DecisionRecord, catalogue: Catalogue) -> DecisionEntryView:
    items = (
        LabelledValue(fixed("label.recorded_at", catalogue), data(record.recorded_at)),
        LabelledValue(fixed("label.decided_by_role", catalogue), fixed(f"role.{record.decided_by_role}", catalogue)),
        LabelledValue(fixed("label.rationale", catalogue), optional(record.rationale, catalogue)),
    )
    return DecisionEntryView(record.decision_id, fixed(f"decision.{record.decision}", catalogue), items)


def build_human_decision_panel(summary: DecisionSummary, catalogue: Catalogue) -> HumanDecisionPanel:
    current = summary.current
    ambiguous = summary.ambiguous
    return HumanDecisionPanel(
        heading=fixed("heading.human_decision", catalogue),
        state=summary.state,
        empty_message=fixed("human.none_recorded", catalogue) if summary.state == "none" else None,
        current=_entry(current.record, catalogue) if current else None,
        recorded_by_person=fixed("human.recorded_by_person", catalogue) if current else None,
        current_tied=tuple(_entry(r, catalogue) for r in current.tied) if current else (),
        ambiguous_message=fixed("notice.N3", catalogue) if ambiguous else None,
        ambiguous_tied=tuple(_entry(r, catalogue) for r in ambiguous.tied) if ambiguous else (),
        history_heading=fixed("heading.earlier_decisions", catalogue),
        history=tuple(_entry(r, catalogue) for r in summary.history),
        not_applying_heading=fixed("heading.decisions_not_applying", catalogue),
        not_applying_message=fixed("notice.N2", catalogue) if summary.not_applying else None,
        not_applying=tuple(NotApplyingView(n.decision_id, n.file_name, data(n.recorded_at)) for n in summary.not_applying),
        invalid=tuple(
            InvalidView(i.file_name, fixed("error.E6.heading", catalogue), fixed("error.E6.body", catalogue, reason=i.reason, file=i.file_name)) for i in summary.invalid
        ),
        record_action=fixed("action.record_decision", catalogue),
    )
