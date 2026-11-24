"""Approved interface copy, transcribed from design.md sections 5.3, 5.7, 5.9 and 6 and quoted strings.

The message catalogue tests compare the catalogue with these values. Sentences of product.md are
compared with the steering file itself and are not repeated here, except for a few spot checks.
"""

from __future__ import annotations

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

FIXED = {
    "not_provided": "Not provided",
    "heading.outcome_panel": "Provisional outcome from the evidence (not a final decision)",
    "heading.human_decision": "Human decision",
    "heading.next_step": "Suggested next step (a person decides)",
    "human.none_recorded": "No human decision recorded. A person makes this decision.",
    "human.recorded_by_person": "Recorded by a person.",
    "heading.earlier_decisions": "Earlier decisions",
    "link.back_to_select": "Back to Select",
    "heading.technical_details": "Technical details",
    "heading.needs_mapping": "Needs mapping",
    "action.record_decision": "Record a human decision",
    "link.skip_to_main": "Skip to main content",
    "status.loading": "Loading",
    "heading.card_supports": "What this evidence supports",
    "heading.card_cannot_establish": "What it cannot establish",
    "heading.decisions_not_applying": "Decision files that do not apply to this dossier",
    "form.record_statement": "You record this decision. It is about the reviewer's decision on this submission. It does not change any annotation.",
}

MESSAGES = {
    "error.E1.heading": "This file cannot be shown",
    "error.E2.heading": "This dossier has no readable format version",
    "error.E2.body": "The app can only show dossiers that state a format version such as 1.0.",
    "error.E3.heading": "This dossier uses an unsupported format version",
    "error.E4.heading": "This dossier is incomplete or damaged",
    "error.E5.heading": "This dossier contradicts itself",
    "error.E6.heading": "This decision file cannot be used",
    "error.E7.heading": "The dossier changed after it was opened",
    "error.E7.body": "No decision was recorded. Reload the dossier and try again.",
    "notice.N1": "This dossier uses a newer minor version than this app. Some optional fields are not shown.",
    "notice.N2": "These decision files refer to this dossier's ID but to different file contents. They are not shown as the decision.",
    "notice.N3": "Two decision files have the same recorded time and different decisions. No decision is shown as current.",
}

# Templates with placeholders, rendered with the values shown in the second element.
TEMPLATES = {
    "error.E1.body": ("{reason}", {"reason": "The file is not valid JSON."}, "The file is not valid JSON."),
    "error.E3.body": ("Version found: {found}. This app reads version {supported}.", {"found": "2.0", "supported": "1.x"}, "Version found: 2.0. This app reads version 1.x."),
    "error.E5.body": ("{rule}", {"rule": "The outcome is 'supported' but the guideline evidence is unavailable."}, "The outcome is 'supported' but the guideline evidence is unavailable."),
    "error.E6.body": ("{reason} File: {file}", {"reason": "The file is not valid JSON.", "file": "x.decision.json"}, "The file is not valid JSON. File: x.decision.json"),
    "guideline_version_not_found": (
        "Guideline evidence unavailable: version {version} was not found in the guideline manifest. No other version was used.",
        {"version": "9.9"},
        "Guideline evidence unavailable: version 9.9 was not found in the guideline manifest. No other version was used.",
    ),
    "decision_value_unmapped": (
        "Decision value '{value}' has no mapping to accepted, rejected or disputed. Add a mapping before this submission can be selected.",
        {"value": "PENDING"},
        "Decision value 'PENDING' has no mapping to accepted, rejected or disputed. Add a mapping before this submission can be selected.",
    ),
}

# The two sentences that product.md defines first. Spot checks in addition to the full comparison with the file.
PRODUCT_SPOT_CHECKS = {
    "qc_sidecar_missing": "Annotation information imported. QC decision evidence unavailable.",
    "timing_data_unavailable": "Timing evidence unavailable: this dataset does not contain comparable duration information.",
}
