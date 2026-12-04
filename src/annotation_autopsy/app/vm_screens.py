"""View models of the Import, Select and error views, and the assembled dossier view. No UI library."""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.app.display import shown_time
from annotation_autopsy.app.decision_summary import EMPTY_SUMMARY, DecisionSummary
from annotation_autopsy.app.import_result import ImportedSubmission, ImportResult, needs_mapping, selectable_submissions
from annotation_autopsy.app.messages import Catalogue
from annotation_autopsy.app.viewmodel import LabelledValue, Notice, Text, data, fixed, optional
from annotation_autopsy.app.vm_cards import CardView, build_cards
from annotation_autopsy.app.vm_decision import HumanDecisionPanel, build_human_decision_panel
from annotation_autopsy.app.vm_dossier import (
    CaseHeader,
    EvidenceSummary,
    OutcomePanel,
    ReviewerRecordView,
    SubmissionView,
    build_case_header,
    build_evidence_summary,
    build_notices,
    build_outcome_panel,
    build_reviewer_record,
    build_submission,
)
from annotation_autopsy.report.dossier_validate import Issue, ValidationResult
from annotation_autopsy.report.forbidden_keys import KeyPath

# ---------------------------------------------------------------- dossier view


@dataclass(frozen=True)
class DossierView:
    """Everything the dossier page shows, in reading order."""

    notices: tuple[Notice, ...]
    case_header: CaseHeader
    outcome: OutcomePanel
    human_decision: HumanDecisionPanel
    submission: SubmissionView
    reviewer_record: ReviewerRecordView
    evidence_summary: EvidenceSummary
    cards: tuple[CardView, ...]
    absent_optional_fields: tuple[str, ...]


def warned_clause_indexes(result: ValidationResult) -> set[int]:
    """Indexes of guideline clauses that carry a W2 warning."""
    indexes: set[int] = set()
    for issue in result.warnings:
        if issue.code == "W2" and len(issue.path) >= 5 and isinstance(issue.path[4], int):
            indexes.add(issue.path[4])
    return indexes


def build_dossier_view(result: ValidationResult, summary: DecisionSummary = EMPTY_SUMMARY, *, catalogue: Catalogue) -> DossierView:
    """The dossier view of a valid dossier. ``result.dossier`` must be set."""
    d = result.dossier
    if d is None:
        raise ValueError("only a valid dossier has a dossier view; build an error view instead")
    return DossierView(
        notices=build_notices(d, result.notices, catalogue),
        case_header=build_case_header(d, catalogue),
        outcome=build_outcome_panel(d, catalogue),
        human_decision=build_human_decision_panel(summary, catalogue),
        submission=build_submission(d, catalogue),
        reviewer_record=build_reviewer_record(d, catalogue),
        evidence_summary=build_evidence_summary(d, catalogue),
        cards=build_cards(d, catalogue, warned_clause_indexes(result)),
        absent_optional_fields=result.absent_optional_fields,
    )


# ---------------------------------------------------------------- error view


@dataclass(frozen=True)
class TechnicalDetail:
    code: str
    path: str


@dataclass(frozen=True)
class ErrorView:
    """E1 to E7. ``problems`` are plain sentences; rule codes and paths sit only in ``technical``."""

    error_view: str
    heading: Text
    body: Text | None
    problems: tuple[Text, ...]
    nothing_shown: Text
    back_link: Text
    technical_heading: Text
    technical: tuple[TechnicalDetail, ...]


def _path_text(path: KeyPath) -> str:
    return "/".join(str(part) for part in path)


def _strip_location(issue: Issue) -> str:
    """The message without its leading ``path: `` part, which ``technical`` already holds."""
    prefix = f"{issue.plain_path}: "
    return issue.message[len(prefix) :] if issue.message.startswith(prefix) else issue.message


def build_error_view(issues: tuple[Issue, ...], catalogue: Catalogue) -> ErrorView:
    """The error view for a refused dossier or decision file. The first error decides which view."""
    errors = tuple(i for i in issues if i.severity == "error")
    if not errors:
        raise ValueError("an error view needs at least one error")
    view = errors[0].error_view or "E4"
    body: Text | None = None
    problems: tuple[Text, ...] = ()
    if view == "E1":
        body = fixed("error.E1.body", catalogue, reason=errors[0].message)
    elif view == "E2":
        body = fixed("error.E2.body", catalogue)
    elif view == "E3":
        body = data(errors[0].message)
    elif view == "E5":
        body = fixed("error.E5.body", catalogue, rule=errors[0].message)
        problems = tuple(data(i.message) for i in errors[1:])
    elif view == "E7":
        body = fixed("error.E7.body", catalogue)
    else:
        problems = tuple(data(f"{i.plain_path}: {_strip_location(i)}") for i in errors)
    return ErrorView(
        error_view=view,
        heading=fixed(f"error.{view}.heading", catalogue),
        body=body,
        problems=problems,
        nothing_shown=fixed("error.nothing_shown", catalogue),
        back_link=fixed("link.back_to_select", catalogue),
        technical_heading=fixed("heading.technical_details", catalogue),
        technical=tuple(TechnicalDetail(i.code, _path_text(i.path)) for i in errors),
    )


def build_changed_dossier_view(catalogue: Catalogue) -> ErrorView:
    """E7: the dossier bytes changed between showing and recording. No decision was recorded."""
    return ErrorView(
        error_view="E7",
        heading=fixed("error.E7.heading", catalogue),
        body=fixed("error.E7.body", catalogue),
        problems=(),
        nothing_shown=fixed("error.nothing_shown", catalogue),
        back_link=fixed("link.back_to_select", catalogue),
        technical_heading=fixed("heading.technical_details", catalogue),
        technical=(),
    )


# ---------------------------------------------------------------- import view


@dataclass(frozen=True)
class FileRow:
    role: Text
    name: Text
    status: Text
    missing_fields: tuple[Text, ...]
    rejected_columns: tuple[Text, ...]


@dataclass(frozen=True)
class UnmappedRow:
    message: Text
    row_count: int
    submissions: tuple[Text, ...]


@dataclass(frozen=True)
class ImportView:
    heading: Text
    files: tuple[FileRow, ...]
    sidecar_message: Text | None
    guideline_messages: tuple[Text, ...]
    join_counts: tuple[LabelledValue, ...]
    needs_mapping_heading: Text
    unmapped: tuple[UnmappedRow, ...]
    review_records_created: int


def build_import_view(result: ImportResult, catalogue: Catalogue) -> ImportView:
    files = tuple(
        FileRow(
            role=fixed(f"role.{f.role}", catalogue),
            name=data(f.name),
            status=fixed(f"file.status.{f.status}", catalogue),
            missing_fields=tuple(data(name) for name in f.missing_fields),
            rejected_columns=tuple(data(name) for name in f.rejected_columns),
        )
        for f in result.files
    )
    sidecar = fixed("qc_sidecar_missing", catalogue) if result.sidecar.status == "missing" else None
    guideline = tuple(
        fixed("guideline_version_not_found", catalogue, version=g.requested_version) if g.reason_code == "guideline_version_not_found" else fixed(g.reason_code, catalogue)
        for g in result.guideline_versions
        if g.reason_code is not None
    )
    counts = (
        LabelledValue(fixed("label.joined", catalogue), data(str(result.join_counts.joined))),
        LabelledValue(fixed("label.ambiguous", catalogue), data(str(result.join_counts.ambiguous))),
        LabelledValue(fixed("label.no_matching_record", catalogue), data(str(result.join_counts.no_matching_record))),
    )
    unmapped = tuple(
        UnmappedRow(fixed("decision_value_unmapped", catalogue, value=u.value), u.row_count, tuple(data(k.text) for k in u.submissions)) for u in result.unmapped_values
    )
    created = 0 if result.sidecar.status == "missing" else sum(1 for s in result.submissions if s.qc_status == "available")
    return ImportView(fixed("heading.import", catalogue), files, sidecar, guideline, counts, fixed("heading.needs_mapping", catalogue), unmapped, created)


# ---------------------------------------------------------------- select view


@dataclass(frozen=True)
class SelectRow:
    key: str
    task_id: Text
    annotation_id: Text
    reviewer_decision: Text
    decision_class: Text
    reviewed_at: Text
    ambiguous: bool
    qc_message: Text | None
    selectable: bool


@dataclass(frozen=True)
class SelectView:
    heading: Text
    rows: tuple[SelectRow, ...]
    empty_message: Text | None
    needs_mapping_heading: Text
    needs_mapping: tuple[SelectRow, ...]


def _row(s: ImportedSubmission, selectable: bool, catalogue: Catalogue, unmapped_value: str | None = None) -> SelectRow:
    if unmapped_value is not None:
        qc_message: Text | None = fixed("decision_value_unmapped", catalogue, value=unmapped_value)
    elif s.reason_code is not None:
        qc_message = fixed(s.reason_code, catalogue)
    else:
        qc_message = None
    return SelectRow(
        key=s.key.text,
        task_id=data(s.task_id),
        annotation_id=optional(s.annotation_id, catalogue),
        reviewer_decision=optional(s.reviewer_decision, catalogue),
        decision_class=fixed(f"class.{s.decision_class}", catalogue) if s.decision_class else fixed("not_provided", catalogue),
        reviewed_at=optional(shown_time(s.reviewed_at), catalogue),
        ambiguous=s.qc_status == "ambiguous",
        qc_message=qc_message,
        selectable=selectable,
    )


def build_select_view(result: ImportResult, catalogue: Catalogue) -> SelectView:
    rows = tuple(_row(s, True, catalogue) for s in selectable_submissions(result))
    value_of = {key: u.value for u in result.unmapped_values for key in u.submissions}
    pending = tuple(_row(s, False, catalogue, value_of[s.key]) for s in needs_mapping(result))
    return SelectView(
        heading=fixed("heading.select", catalogue),
        rows=rows,
        empty_message=fixed("select.empty", catalogue) if not rows else None,
        needs_mapping_heading=fixed("heading.needs_mapping", catalogue),
        needs_mapping=pending,
    )
