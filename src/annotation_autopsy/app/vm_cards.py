"""View model of the three evidence cards (design 6, requirements 9 to 12). This module imports no UI library."""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.app.display import format_duration
from annotation_autopsy.app.messages import Catalogue
from annotation_autopsy.app.viewmodel import AVAILABILITY_STYLE, LabelledValue, Text, data, fixed
from annotation_autopsy.app.vm_dossier import CARD_ANCHORS, finding_anchor, reason_message
from annotation_autopsy.report.dossier_format import Dossier, GuidelineCard, PeerExpertCard, TimingCard

AnyCard = GuidelineCard | PeerExpertCard | TimingCard


@dataclass(frozen=True)
class FindingView:
    anchor: str
    part: Text
    text: Text
    direction: Text


@dataclass(frozen=True)
class UnavailablePartView:
    part: Text
    message: Text
    missing_inputs: tuple[Text, ...]
    detail: Text | None


@dataclass(frozen=True)
class ClauseView:
    clause_id: Text
    role: Text
    text: Text  # exact, never shortened
    meta: tuple[LabelledValue, ...]
    applies_because: Text
    warning: Text | None


@dataclass(frozen=True)
class DetailRow:
    items: tuple[LabelledValue, ...]


@dataclass(frozen=True)
class CardView:
    anchor: str
    card_type: str
    title: Text
    availability_label: Text
    availability_class: str
    availability_shape: str
    unavailable: bool
    summary: Text | None
    supports_heading: Text
    supports: tuple[Text, ...]
    cannot_establish_heading: Text
    cannot_establish: tuple[Text, ...]
    findings_heading: Text
    findings: tuple[FindingView, ...]
    unavailable_heading: Text
    unavailable_parts: tuple[UnavailablePartView, ...]
    detail_heading: Text
    clauses: tuple[ClauseView, ...] = ()
    detail_rows: tuple[DetailRow, ...] = ()
    notices: tuple[Text, ...] = ()


def _number(value: float | int | None, unit: str | None, catalogue: Catalogue) -> Text:
    if value is None:
        return fixed("not_provided", catalogue)
    if unit == "ms":  # display only: the stored value stays in milliseconds
        return data(format_duration(value))
    return data(f"{value} {unit}" if unit else f"{value}")


def _lv(key: str, value: Text, catalogue: Catalogue) -> LabelledValue:
    return LabelledValue(fixed(key, catalogue), value)


def _clauses(card: GuidelineCard, warned: set[int], catalogue: Catalogue) -> tuple[ClauseView, ...]:
    if card.detail is None:
        return ()
    views: list[ClauseView] = []
    for index, clause in enumerate(card.detail.clauses):
        meta = (
            _lv("label.clause_version", data(card.detail.guideline_version), catalogue),
            _lv("label.clause_file", data(clause.source_file), catalogue),
            _lv("label.clause_lines", data(f"{clause.line_start}" if clause.line_start == clause.line_end else f"{clause.line_start}-{clause.line_end}"), catalogue),
        )
        views.append(
            ClauseView(
                clause_id=data(clause.clause_id),
                role=fixed(f"role.{clause.role}", catalogue),
                text=data(clause.text),
                meta=meta,
                applies_because=data(clause.applies_because),
                warning=fixed("warning.clause_text_differs", catalogue) if index in warned else None,
            )
        )
    return tuple(views)


def _peer_rows(card: PeerExpertCard, catalogue: Catalogue) -> tuple[DetailRow, ...]:
    d = card.detail
    if d is None:
        return ()
    rows: list[DetailRow] = []
    if d.benchmark is not None:
        rows.append(DetailRow((_lv("label.benchmark", data(d.benchmark.name), catalogue), _lv("label.benchmark_relevance", data(d.benchmark.relevance_statement), catalogue))))
    if d.peer is not None:
        counts = ", ".join(f"{c.answer}: {c.count}" for c in d.peer.answer_counts)
        rows.append(
            DetailRow(
                (
                    _lv("label.peer_raters", data(f"{d.peer.rater_count} ({counts})"), catalogue),
                    _lv("label.peer_agreeing", fixed("peer.agreeing_count", catalogue, agreeing=d.peer.agreeing_with_submission, compared=d.peer.compared), catalogue),
                )
            )
        )
    if d.expert is not None:
        labels = ", ".join(f"{c.label}: {c.count}" for c in d.expert.label_counts)
        rows.append(
            DetailRow(
                (
                    _lv("label.expert_labels", data(f"{d.expert.expert_label_count} ({labels})"), catalogue),
                    _lv("label.expert_match", fixed(f"match.{d.expert.matches_submission}", catalogue), catalogue),
                )
            )
        )
    return tuple(rows)


def _timing_rows(card: TimingCard, catalogue: Catalogue) -> tuple[DetailRow, ...]:
    d = card.detail
    if d is None:
        return ()
    head = [
        _lv("label.duration_basis", fixed(f"basis.{d.duration_basis}", catalogue), catalogue),
        _lv("label.history_window", data(str(d.history_window.worker_task_count)), catalogue),
    ]
    if d.reference is not None:
        head.append(_lv("label.timing_reference", data(f"{d.reference.description} ({d.reference.record_count})"), catalogue))
    rows = [DetailRow(tuple(head))]
    for o in d.observations:
        rows.append(
            DetailRow(
                (
                    LabelledValue(fixed(f"part.{o.part}", catalogue), data(o.description)),
                    _lv("label.measured", _number(o.measured_value, o.unit, catalogue), catalogue),
                    _lv("label.reference_value", _number(o.reference_value, o.unit, catalogue), catalogue),
                    LabelledValue(fixed("label.summary", catalogue), fixed(f"comparison.{o.comparison}", catalogue)),
                )
            )
        )
    return tuple(rows)


def build_card(d: Dossier, card: AnyCard, catalogue: Catalogue, warned_clauses: set[int] | None = None) -> CardView:
    css_class, shape = AVAILABILITY_STYLE[card.availability]
    unavailable = card.availability == "unavailable"
    findings = tuple(
        FindingView(finding_anchor(card.card_id, f.finding_id), fixed(f"part.{f.part}", catalogue), data(f.text), fixed(f"direction.{f.direction}", catalogue))
        for f in card.findings
    )
    parts = tuple(
        UnavailablePartView(
            part=fixed(f"part.{p.part}", catalogue),
            message=reason_message(p.reason_code, catalogue, d),
            missing_inputs=tuple(data(i) for i in p.missing_inputs),
            detail=data(p.detail) if p.detail is not None else None,
        )
        for p in card.unavailable_parts
    )
    clauses: tuple[ClauseView, ...] = ()
    rows: tuple[DetailRow, ...] = ()
    notices: tuple[Text, ...] = ()
    if isinstance(card, GuidelineCard):
        clauses = _clauses(card, warned_clauses or set(), catalogue)
    elif isinstance(card, PeerExpertCard):
        rows = _peer_rows(card, catalogue)
    else:
        rows = _timing_rows(card, catalogue)
        if card.detail is not None and card.detail.duration_basis == "start_completion_events":
            notices = (fixed("timing_elapsed_notice", catalogue),)
    return CardView(
        anchor=CARD_ANCHORS[card.card_type],
        card_type=card.card_type,
        title=data(card.title),
        availability_label=fixed(f"availability.{card.availability}", catalogue),
        availability_class=css_class,
        availability_shape=shape,
        unavailable=unavailable,
        summary=data(card.summary) if card.summary is not None else None,
        supports_heading=fixed("heading.card_supports", catalogue),
        supports=tuple(data(s) for s in card.what_it_supports),
        cannot_establish_heading=fixed("heading.card_cannot_establish", catalogue),
        cannot_establish=tuple(data(s) for s in card.cannot_establish),
        findings_heading=fixed("heading.findings", catalogue),
        findings=findings,
        unavailable_heading=fixed("heading.unavailable_parts", catalogue),
        unavailable_parts=parts,
        detail_heading=fixed("heading.details", catalogue),
        clauses=clauses,
        detail_rows=rows,
        notices=notices,
    )


CARD_ORDER = ("guideline", "peer_expert_reference", "timing_anomaly")


def build_cards(d: Dossier, catalogue: Catalogue, warned_clauses: set[int] | None = None) -> tuple[CardView, ...]:
    """The three cards in the fixed display order, whatever their order in the file."""
    by_type = {card.card_type: card for card in d.evidence_cards}
    return tuple(build_card(d, by_type[t], catalogue, warned_clauses if t == "guideline" else None) for t in CARD_ORDER)
