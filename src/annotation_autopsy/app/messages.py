"""The message catalogue: every fixed interface string, in one place, keyed by name.

An entry is ``approved`` or ``blocked``. Approved entries carry wording that the user approved: the
steering sentences in ``product.md``, the copy in ``design.md`` and the interface strings approved at the
Q20 gate (task 3.2). No entry is blocked now. Any future string that is not yet approved is added as
blocked; the release catalogue ``CATALOGUE`` never renders a blocked entry, and only the development
catalogue does.

Placeholders are ``{version}``, ``{value}`` and the few named ones shown in the text. This module imports
no UI library.
"""

from __future__ import annotations

import string
from dataclasses import dataclass
from typing import Literal

Status = Literal["approved", "blocked"]

PENDING_SOURCE = "pending approval (proposed, not approved)"
Q20_SOURCE = "Q20 gate (approved by the user)"


class MessageError(Exception):
    """The key is unknown or a placeholder has no value."""


class BlockedMessageError(MessageError):
    """The entry is blocked and the catalogue is not in development mode."""


@dataclass(frozen=True)
class Entry:
    key: str
    text: str
    status: Status
    source: str
    shown_where: str

    @property
    def placeholders(self) -> tuple[str, ...]:
        names = [name for _, name, _, _ in string.Formatter().parse(self.text) if name]
        return tuple(dict.fromkeys(names))


def _approved(key: str, text: str, source: str, shown_where: str) -> Entry:
    return Entry(key, text, "approved", source, shown_where)


def _q20(key: str, text: str, shown_where: str) -> Entry:
    return Entry(key, text, "approved", Q20_SOURCE, shown_where)


# ---------------------------------------------------------------- approved: sentences of product.md and design 5.6

_PRODUCT = "product.md"
_D56 = "design.md 5.6"
_REASON_SENTENCES: tuple[Entry, ...] = (
    _approved("qc_sidecar_missing", "Annotation information imported. QC decision evidence unavailable.", _PRODUCT, "Import screen; Dossier view, reviewer-record panel"),
    _approved("qc_join_ambiguous", "QC decision evidence marked ambiguous: this review record matches more than one annotation, so none is assigned.", _PRODUCT, "Select screen; Dossier view, reviewer-record panel"),
    _approved("qc_no_matching_record", "QC decision evidence unavailable: no review record matches this annotation.", _PRODUCT, "Select screen; Dossier view, reviewer-record panel"),
    _approved("timing_data_unavailable", "Timing evidence unavailable: this dataset does not contain comparable duration information.", _PRODUCT, "Dossier view, timing card"),
    _approved("timing_single_submission", "Timing evidence unavailable: timing variation, intervals and gaps need several tasks from the same worker, and only one is available.", _PRODUCT, "Dossier view, timing card"),
    _approved("timing_no_reference_data", "Timing evidence unavailable: no task-specific reference data is available for this task type.", _PRODUCT, "Dossier view, timing card"),
    _approved("timing_elapsed_notice", "Start and completion times measure elapsed time, not necessarily active working time.", _PRODUCT, "Dossier view, timing card"),
    _approved("guideline_version_not_found", "Guideline evidence unavailable: version {version} was not found in the guideline manifest. No other version was used.", _PRODUCT, "Import screen; Dossier view, guideline card"),
    _approved("guideline_manifest_missing", "Guideline evidence unavailable: no guideline manifest was provided.", _PRODUCT, "Import screen; Dossier view, guideline card"),
    _approved("guideline_no_applicable_clause", "Guideline evidence unavailable: no applicable guideline clause was found. This neither supports nor contradicts the reviewer's reason.", _PRODUCT, "Dossier view, guideline card"),
    _approved("peer_expert_no_data", "Peer and expert evidence unavailable: this dataset has no other ratings or expert labels for this task.", _PRODUCT, "Dossier view, peer and expert card"),
    _approved("peer_expert_benchmark_not_relevant", "Peer and expert evidence unavailable: the available benchmark is not relevant to this task.", _PRODUCT, "Dossier view, peer and expert card"),
    _approved("peer_data_missing", "Peer reference unavailable: no other raters' answers are available for this task.", _PRODUCT, "Dossier view, peer and expert card"),
    _approved("expert_data_missing", "Expert reference unavailable: no expert label is available for this task.", _PRODUCT, "Dossier view, peer and expert card"),
    _approved("decision_value_unmapped", "Decision value '{value}' has no mapping to accepted, rejected or disputed. Add a mapping before this submission can be selected.", _PRODUCT, "Import screen; Select screen, Needs mapping list"),
)

# ---------------------------------------------------------------- approved: outcomes (product.md meanings, design 6 names)

OUTCOME_MEANINGS = {
    "supported": "An applicable rule requires rejection, and the submission violates it",
    "contradicted": "An applicable rule or explicit evidence directly contradicts the reviewer's stated reason",
    "conflicting_or_ambiguous": "Applicable rules conflict, or the relevant instruction is genuinely ambiguous",
    "insufficient_evidence": "Necessary evidence or rules are missing or incomplete",
}
OUTCOME_NAMES = {
    "supported": "Evidence is consistent with the reviewer's reason",
    "contradicted": "Evidence does not match the reviewer's reason",
    "conflicting_or_ambiguous": "Guideline is conflicting or unclear",
    "insufficient_evidence": "Not enough evidence to assess",
}
ACTION_LABELS = {
    "check_guideline_clause": "Check the guideline clause",
    "request_more_evidence": "Request more evidence",
    "discuss_with_reviewer": "Discuss with the reviewer",
    "refer_for_second_review": "Refer for second review",
    "no_further_action": "No further action suggested",
}
DECISION_LABELS = {
    "uphold_reviewer_decision": "Uphold the reviewer's decision",
    "overturn_reviewer_decision": "Overturn the reviewer's decision",
    "need_more_information": "More information needed",
    "refer_for_second_review": "Refer for second review",
}
ROLE_LABELS = {"qa_lead": "QA lead", "project_manager": "Project manager", "reviewer": "Reviewer", "other": "Other"}
AVAILABILITY_LABELS = {"available": "Available", "partially_available": "Partly available", "unavailable": "Unavailable"}
STEP_NAMES = {"import": "Import", "select": "Select", "dossier": "Dossier"}

_D6 = "design.md 6"
_D53 = "design.md 5.3"
_D57 = "design.md 5.7"
_D59 = "design.md 5.9"
_QUOTED = "design.md (quoted, approved as written)"

_LABELS: tuple[Entry, ...] = (
    *(_approved(f"outcome.{label}.meaning", text, _PRODUCT, "Dossier view, outcome panel") for label, text in OUTCOME_MEANINGS.items()),
    *(_approved(f"outcome.{label}.name", text, _D6, "Dossier view, outcome panel") for label, text in OUTCOME_NAMES.items()),
    *(_approved(f"action.{value}", text, _D53, "Dossier view, outcome panel") for value, text in ACTION_LABELS.items()),
    *(_approved(f"decision.{value}", text, _D57, "Dossier view, human decision panel; record form") for value, text in DECISION_LABELS.items()),
    *(_approved(f"role.{value}", text, _D57, "Dossier view, human decision panel; record form") for value, text in ROLE_LABELS.items()),
    *(_approved(f"availability.{value}", text, _D6, "Dossier view, evidence cards") for value, text in AVAILABILITY_LABELS.items()),
    *(_approved(f"step.{value}", text, _D6, "Step list") for value, text in STEP_NAMES.items()),
    _approved("not_provided", "Not provided", _D6, "Dossier view, wherever an optional field is absent"),
    _approved("heading.outcome_panel", "Provisional outcome from the evidence (not a final decision)", _D6, "Dossier view, outcome panel"),
    _approved("heading.human_decision", "Human decision", _D6, "Dossier view, human decision panel"),
    _approved("heading.next_step", "Suggested next step (a person decides)", _D6, "Dossier view, outcome panel"),
    _approved("human.none_recorded", "No human decision recorded. A person makes this decision.", _D6, "Dossier view, human decision panel"),
    _approved("human.recorded_by_person", "Recorded by a person.", _D6, "Dossier view, human decision panel"),
)

# ---------------------------------------------------------------- approved: messages E1 to E7 and N1 to N4 (design 5.9)

_MESSAGES: tuple[Entry, ...] = (
    _approved("error.E1.heading", "This file cannot be shown", _D59, "Error view E1"),
    _approved("error.E1.body", "{reason}", _D59, "Error view E1"),
    _approved("error.E2.heading", "This dossier has no readable format version", _D59, "Error view E2"),
    _approved("error.E2.body", "The app can only show dossiers that state a format version such as 1.0.", _D59, "Error view E2"),
    _approved("error.E3.heading", "This dossier uses an unsupported format version", _D59, "Error view E3"),
    _approved("error.E3.body", "Version found: {found}. This app reads version {supported}.", _D59, "Error view E3"),
    _approved("error.E4.heading", "This dossier is incomplete or damaged", _D59, "Error view E4"),
    _approved("error.E5.heading", "This dossier contradicts itself", _D59, "Error view E5"),
    _approved("error.E5.body", "{rule}", _D59, "Error view E5"),
    _approved("error.E6.heading", "This decision file cannot be used", _D59, "Error view E6"),
    _approved("error.E6.body", "{reason} File: {file}", _D59, "Error view E6"),
    _approved("error.E7.heading", "The dossier changed after it was opened", _D59, "Error view E7"),
    _approved("error.E7.body", "No decision was recorded. Reload the dossier and try again.", _D59, "Error view E7"),
    _approved("notice.N1", "This dossier uses a newer minor version than this app. Some optional fields are not shown.", _D59, "Dossier view, above the dossier"),
    _approved("notice.N2", "These decision files refer to this dossier's ID but to different file contents. They are not shown as the decision.", _D59, "Dossier view, human decision panel"),
    _approved("notice.N3", "Two decision files have the same recorded time and different decisions. No decision is shown as current.", _D59, "Dossier view, human decision panel"),
    _approved("heading.earlier_decisions", "Earlier decisions", _D59, "Dossier view, human decision panel"),
)

_STEP_NOTES: tuple[Entry, ...] = (
    _approved("step.select.locked", "Available after files are imported.", "user decision (step list)", "Step list, while Select is locked"),
    _approved("step.dossier.locked", "Available after a submission is selected.", "user decision (step list)", "Step list, while Dossier is locked"),
)

_PEER_COUNT: tuple[Entry, ...] = (
    _approved("peer.agreeing_count", "{agreeing} of {compared}", "user decision (peer card)", "Peer and expert card, Agreeing with the submission"),
)

# ---------------------------------------------------------------- approved: strings that design.md quotes (task 3.2 rule)

_QUOTED_ENTRIES: tuple[Entry, ...] = (
    _approved("link.back_to_select", "Back to Select", _QUOTED, "Error views"),
    _approved("heading.technical_details", "Technical details", _QUOTED, "Error views, collapsed section"),
    _approved("heading.needs_mapping", "Needs mapping", _QUOTED, "Import screen; Select screen"),
    _approved("action.record_decision", "Record a human decision", _QUOTED, "Dossier view, human decision panel"),
    _approved("link.skip_to_main", "Skip to main content", _QUOTED, "First focusable element of every page"),
    _approved("status.loading", "Loading", _QUOTED, "Select screen, waiting state"),
    _approved("heading.card_supports", "What this evidence supports", _QUOTED, "Evidence cards"),
    _approved("heading.card_cannot_establish", "What it cannot establish", _QUOTED, "Evidence cards"),
    _approved("heading.decisions_not_applying", "Decision files that do not apply to this dossier", _QUOTED, "Dossier view, human decision panel"),
    _approved("form.record_statement", "You record this decision. It is about the reviewer's decision on this submission. It does not change any annotation.", _QUOTED, "Record form"),
)

# ---------------------------------------------------------------- approved at the Q20 gate (task 3.2)

_Q20: tuple[Entry, ...] = (
    _q20("app.name", "Annotation Autopsy", "Top bar; page titles"),
    _q20("banner.constructed.heading", "Constructed demonstration data", "Dossier view, top banner"),
    _q20("banner.constructed.body", "This dossier is made up for demonstration. It contains no real annotator, worker or reviewer data.", "Dossier view, top banner"),
    _q20("heading.on_this_page", "On this page", "Dossier view, contents list"),
    # case header and section headings
    _q20("label.task_id", "Task ID", "Dossier view, case header; Select table"),
    _q20("label.annotation_id", "Annotation ID", "Dossier view, case header; Select table"),
    _q20("label.task_type", "Task type", "Dossier view, case header"),
    _q20("label.guideline_version", "Guideline version", "Dossier view, case header"),
    _q20("label.dossier_id", "Dossier ID", "Dossier view, case header"),
    _q20("label.generated_at", "Generated at", "Dossier view, case header"),
    _q20("heading.submission", "Submission", "Dossier view"),
    _q20("heading.reviewer_record", "Reviewer record", "Dossier view"),
    _q20("heading.evidence_summary", "Evidence summary", "Dossier view"),
    _q20("heading.supporting", "Supporting evidence", "Dossier view, evidence summary"),
    _q20("heading.contradicting", "Contradicting evidence", "Dossier view, evidence summary"),
    _q20("heading.context", "Context", "Dossier view, evidence summary"),
    _q20("heading.missing_information", "Missing information", "Dossier view, evidence summary"),
    _q20("heading.evidence_cards", "Evidence cards", "Dossier view"),
    _q20("heading.findings", "Findings", "Evidence cards"),
    _q20("heading.unavailable_parts", "Unavailable parts", "Evidence cards"),
    _q20("heading.details", "Details", "Evidence cards"),
    _q20("label.summary", "Summary", "Evidence cards"),
    _q20("label.missing_inputs", "Missing inputs", "Evidence cards, unavailable parts"),
    # submission and reviewer record
    _q20("label.submitted_answer", "Submitted answer", "Dossier view, submission"),
    _q20("label.submitted_at", "Submitted at", "Dossier view, submission"),
    _q20("label.reviewer_id", "Reviewer ID", "Dossier view, reviewer record"),
    _q20("label.reviewer_decision", "Reviewer decision (source value)", "Dossier view, reviewer record; Select table"),
    _q20("label.decision_class", "Decision class", "Dossier view, reviewer record; Select table"),
    _q20("label.reviewer_reason", "Reviewer reason", "Dossier view, reviewer record"),
    _q20("label.reviewed_at", "Reviewed at", "Dossier view, reviewer record; Select table"),
    _q20("class.accepted", "Accepted", "Decision class values"),
    _q20("class.rejected", "Rejected", "Decision class values"),
    _q20("class.disputed", "Disputed", "Decision class values"),
    # clause block
    _q20("label.clause", "Clause", "Guideline card, clause block"),
    _q20("label.clause_role", "Role", "Guideline card, clause block"),
    _q20("label.clause_version", "Version", "Guideline card, clause block"),
    _q20("label.clause_file", "File", "Guideline card, clause block"),
    _q20("label.clause_lines", "Lines", "Guideline card, clause block"),
    _q20("role.applicable_rule", "Applicable rule", "Clause roles"),
    _q20("role.exception", "Exception", "Clause roles"),
    _q20("role.conflicting_rule", "Conflicting rule", "Clause roles"),
    _q20("role.ambiguous_wording", "Ambiguous wording", "Clause roles"),
    _q20("warning.clause_text_differs", "Warning: the stored text differs from the guideline file.", "Guideline card, clause block (rule W2)"),
    # findings and parts
    _q20("direction.supports_reviewer_reason", "Supports the reviewer's reason", "Findings"),
    _q20("direction.contradicts_reviewer_reason", "Contradicts the reviewer's reason", "Findings"),
    _q20("direction.context_only", "Context only", "Findings"),
    _q20("part.guideline_version", "Guideline version", "Unavailable parts"),
    _q20("part.applicable_clauses", "Applicable clauses", "Unavailable parts"),
    _q20("part.peer_reference", "Peer reference", "Unavailable parts"),
    _q20("part.expert_reference", "Expert reference", "Unavailable parts"),
    _q20("part.short_duration", "Short task durations", "Unavailable parts"),
    _q20("part.timing_variation", "Timing variation", "Unavailable parts"),
    _q20("part.submission_intervals", "Intervals between submissions", "Unavailable parts"),
    _q20("part.unusual_gaps", "Unusual gaps", "Unavailable parts"),
    # peer and expert detail
    _q20("label.benchmark", "Benchmark", "Peer and expert card"),
    _q20("label.benchmark_relevance", "Relevance to this task", "Peer and expert card"),
    _q20("label.peer_raters", "Other raters", "Peer and expert card"),
    _q20("label.peer_agreeing", "Agreeing with the submission", "Peer and expert card"),
    _q20("label.expert_labels", "Expert labels", "Peer and expert card"),
    _q20("label.expert_match", "Matches the submission", "Peer and expert card"),
    _q20("match.yes", "Yes", "Peer and expert card"),
    _q20("match.no", "No", "Peer and expert card"),
    _q20("match.not_comparable", "Not comparable", "Peer and expert card"),
    # timing detail
    _q20("label.duration_basis", "Duration basis", "Timing card"),
    _q20("basis.recorded_duration", "Recorded duration", "Timing card"),
    _q20("basis.start_completion_events", "Start and completion events", "Timing card"),
    _q20("basis.none", "No usable duration data", "Timing card"),
    _q20("label.history_window", "Tasks in the history window", "Timing card"),
    _q20("label.timing_reference", "Reference data", "Timing card"),
    _q20("label.measured", "Measured", "Timing card"),
    _q20("label.reference_value", "Reference", "Timing card"),
    _q20("comparison.below_reference_range", "Below the reference range", "Timing card"),
    _q20("comparison.within_reference_range", "Within the reference range", "Timing card"),
    _q20("comparison.above_reference_range", "Above the reference range", "Timing card"),
    _q20("comparison.not_compared", "Not compared", "Timing card"),
    # human decision panel, record form and confirmation
    _q20("label.recorded_at", "Recorded at", "Human decision panel; history"),
    _q20("label.decided_by_role", "Role", "Human decision panel; record form"),
    _q20("label.rationale", "Rationale", "Human decision panel; history"),
    _q20("field.decision", "Decision", "Record form"),
    _q20("field.role", "Your role", "Record form"),
    _q20("field.rationale", "Rationale (optional)", "Record form"),
    _q20("form.history_note", "This new decision becomes the current decision. The earlier decision moves to the history.", "Record form, when a current decision exists"),
    _q20("confirm.repeat", "You are about to record this decision for dossier {dossier_id}: {decision}.", "Confirmation step"),
    _q20("button.confirm", "Confirm and record", "Confirmation step"),
    _q20("button.cancel", "Cancel", "Record form; confirmation step"),
    _q20("button.reload", "Reload the dossier", "Error view E7"),
    _q20("decision.recorded_ok", "The decision was recorded as a new file.", "After recording"),
    # import and select
    _q20("heading.import", "Import files", "Import screen"),
    _q20("heading.import_files", "Files", "Import screen"),
    _q20("button.choose_files", "Choose files", "Import screen"),
    _q20("button.import", "Import", "Import screen"),
    _q20("role.records", "Annotation records", "Import screen, file roles"),
    _q20("role.sidecar", "QC decision sidecar", "Import screen, file roles"),
    _q20("role.guideline", "Guideline file", "Import screen, file roles"),
    _q20("role.manifest", "Guideline manifest", "Import screen, file roles"),
    _q20("role.decision_mapping", "Decision mapping", "Import screen, file roles"),
    _q20("file.status.read", "Read", "Import screen, file status"),
    _q20("file.status.missing", "Missing", "Import screen, file status"),
    _q20("file.status.rejected", "Rejected", "Import screen, file status"),
    _q20("label.missing_fields", "Missing fields", "Import screen"),
    _q20("label.rejected_columns", "Rejected columns", "Import screen"),
    _q20("heading.join_counts", "Join results", "Import screen"),
    _q20("label.joined", "Joined", "Import screen"),
    _q20("label.ambiguous", "Ambiguous", "Import screen; Select table"),
    _q20("label.no_matching_record", "No matching record", "Import screen"),
    _q20("heading.guideline_versions", "Guideline versions", "Import screen"),
    _q20("heading.select", "Select a submission", "Select screen"),
    _q20("select.empty", "No rejected or disputed submissions were found.", "Select screen"),
    _q20("button.select_submission", "Select this submission", "Select screen"),
    _q20("label.qc_evidence", "QC evidence", "Select table"),
    _q20("link.back_to_import", "Back to Import", "Select screen"),
    # error views
    _q20("error.nothing_shown", "Nothing from this file is shown.", "Error views"),
    _q20("error.provider_failed", "The dossier could not be loaded. {reason}", "Select screen, provider failure"),
    # page titles
    _q20("title.import", "Import", "Page title"),
    _q20("title.select", "Select", "Page title"),
    _q20("title.dossier", "Dossier", "Page title"),
    _q20("title.decision_form", "Record a human decision", "Page title"),
    _q20("title.decision_confirm", "Confirm the decision", "Page title"),
    _q20("title.error", "This page cannot be shown", "Page title"),
)

ENTRIES: tuple[Entry, ...] = (*_REASON_SENTENCES, *_LABELS, *_MESSAGES, *_STEP_NOTES, *_PEER_COUNT, *_QUOTED_ENTRIES, *_Q20)


class Catalogue:
    """Looks up and renders entries. Blocked entries render only in development mode."""

    def __init__(self, entries: tuple[Entry, ...] = ENTRIES, *, allow_blocked: bool = False) -> None:
        by_key: dict[str, Entry] = {}
        for entry in entries:
            if entry.key in by_key:
                raise MessageError(f"duplicate catalogue key: {entry.key}")
            by_key[entry.key] = entry
        self._entries = by_key
        self.allow_blocked = allow_blocked

    def keys(self) -> tuple[str, ...]:
        return tuple(self._entries)

    def entry(self, key: str) -> Entry:
        try:
            return self._entries[key]
        except KeyError:
            raise MessageError(f"unknown catalogue key: {key}") from None

    def blocked_keys(self) -> tuple[str, ...]:
        return tuple(key for key, entry in self._entries.items() if entry.status == "blocked")

    def render(self, key: str, **values: object) -> str:
        entry = self.entry(key)
        if entry.status == "blocked" and not self.allow_blocked:
            raise BlockedMessageError(f"catalogue entry '{key}' is blocked until its wording is approved")
        missing = [name for name in entry.placeholders if name not in values]
        if missing:
            raise MessageError(f"catalogue entry '{key}' needs a value for: {', '.join(missing)}")
        return entry.text.format(**{name: values[name] for name in entry.placeholders})


CATALOGUE = Catalogue()
DEVELOPMENT = Catalogue(allow_blocked=True)
