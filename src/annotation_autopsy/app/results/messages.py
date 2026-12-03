"""Fixed text of the Stage 11 results pages, kept apart from the approved app catalogue until its wording is approved.

Every entry here is ``blocked`` (proposed wording). The release catalogue renders a blocked entry only in development
mode; once the owner approves the wording, each entry's status becomes ``approved`` with the approval as its source.
"""

from __future__ import annotations

from annotation_autopsy.app.messages import PENDING_SOURCE, Catalogue, Entry

APPROVED_SOURCE = "app-results wording (approved by the owner)"


def _p(key: str, text: str, where: str) -> Entry:
    return Entry(key, text, "blocked", PENDING_SOURCE, where)


def _a(key: str, text: str, where: str) -> Entry:
    """An entry whose wording the owner approved (switched by scripts/approve_results_wording.py)."""
    return Entry(key, text, "approved", APPROVED_SOURCE, where)


ENTRIES: tuple[Entry, ...] = (
    _a("results.title.rubric", "Rubric comparison", "Page title"),
    _a("results.pending", "This result is pending: {what}. No figures are shown until it exists.", "Results pages, pending state"),
    _a("results.pending.rubric", "the rubric comparison has not been generated yet", "Rubric page, pending state"),
    _a("results.error", "This result cannot be shown because a check failed. No figures are shown.", "Results pages, error state"),
    _a("results.error.item", "{file}: {check}", "Results pages, error state list"),
    _a("results.ghost_alt", "A small friendly ghost", "Mascot alternative text"),
    _a("results.rubric.intro", "Annotator A and four models labelled the same 24 controlled items. Each figure is a count out of its denominator, with the 95 percent Wilson interval that the report records for these items only. The interval does not make this small comparison representative of other annotators or workers.", "Rubric page"),
    _a("results.rubric.no_ai_detection", "This comparison does not detect AI use and says nothing about other workers.", "Rubric page"),
    _a("results.rubric.heading.annotator", "Annotator A against the design key", "Rubric page"),
    _a("results.rubric.heading.models", "Models against the design key", "Rubric page"),
    _a("results.rubric.heading.a2", "Sentence-count amendment (A2)", "Rubric page"),
    _a("results.rubric.heading.repeat", "Consistency on parallel items", "Rubric page"),
    _a("results.rubric.heading.labels", "Label counts", "Rubric page"),
    _a("results.rubric.heading.timing", "Timing", "Rubric page"),
    _a("results.rubric.measure.prefers_stronger_response", "Prefers the stronger response", "Rubric page"),
    _a("results.rubric.measure.marked_minor_or_major", "Planted issue marked Minor or Major", "Rubric page"),
    _a("results.rubric.measure.marked_at_planted_severity", "At the planted severity", "Rubric page"),
    _a("results.rubric.measure.applicability_matches_coverage", "Not applicable matches the coverage matrix", "Rubric page"),
    _a("results.rubric.measure.same_role_preference", "Same preference on parallel items", "Rubric page"),
    _a("results.rubric.measure.same_labels_for_corresponding_responses", "Same labels on corresponding responses", "Rubric page"),
    _a("results.rubric.repeat_note", "Consistency is measured on parallel items with different wording, not on identical items.", "Rubric page"),
    _a("results.rubric.a2.annotator", "Annotator A: {valid_original} of {items} valid under the original count, {valid_amended} under the amended count, {differ} differences.", "Rubric page"),
    _a("results.rubric.a2.model", "{model}: {items} items made valid, {attempts} attempts reclassified.", "Rubric page"),
    _a("results.rubric.figure", "{count} of {denominator} {unit}s", "Rubric page"),
    _a("results.rubric.interval", "95 percent interval {low} to {high}", "Rubric page"),
    _a("results.rubric.timing.annotator", "Annotator A, elapsed submission time per item (not active working time): median {median} seconds.", "Rubric page"),
    _a("results.rubric.timing.model", "{model}, request time of the valid answer: median {median} seconds.", "Rubric page"),
    _a("results.rubric.column.labeller", "Labeller", "Rubric page"),
    _p("results.title.engine_dev", "Engine results on the dev cases", "Page title"),
    _p("results.title.engine_case", "Engine judgement for one dev case", "Page title"),
    _p("results.pending.engine_dev", "the engine has not been run and scored on the sealed dev cases yet", "Engine dev page, pending state"),
    _p("results.engine.intro", "Each configuration's figures are copied from the scorer. An engine failure counts as an error.", "Engine dev page"),
    _p("results.engine.incomplete", "Incomplete: the {name} configuration is not shown because its result is pending or failed a check.", "Engine dev page"),
    _p("results.engine.configuration", "Configuration: {name} (run {run_id})", "Engine dev page"),
    _p("results.engine.column.case", "Case", "Engine dev page"),
    _p("results.engine.column.outcome", "Returned outcome", "Engine dev page"),
    _p("results.engine.column.path", "Path", "Engine dev page"),
    _p("results.engine.failure", "Engine failure. Failed checks: {checks}", "Engine case page"),
    _p("results.engine.outcome", "Outcome: {outcome} (basis: {basis})", "Engine case page"),
    _p("results.engine.heading.rules", "Deciding rules", "Engine case page"),
    _p("results.engine.heading.quotes", "Rule quotes", "Engine case page"),
    _p("results.engine.heading.spans", "Spans", "Engine case page"),
    _p("results.engine.heading.qc_reason", "QC reason", "Engine case page"),
    _p("results.engine.quote", "{rule}: {text}", "Engine case page"),
    _p("results.engine.span_unmatched", "(not matched to the source text, so not highlighted)", "Engine case page"),
    _p("results.engine.spans_unavailable", "Spans are unavailable for this case (no answered call record).", "Engine case page"),
    _p("results.engine.back", "Back to the engine results", "Engine case page"),
    _p("results.title.watch", "Annotator watch report", "Page title"),
    _p("results.pending.watch", "the watch report has not been generated yet", "Watch page, pending state"),
    _p("results.watch.provenance", "Constructed demonstration from the simulated Stage 5 cohort. No real worker is flagged.", "Watch page"),
    _p("results.watch.heading.signals", "Signals, each shown separately", "Watch page"),
    _p("results.watch.signal", "Signal {code}: {count} flag(s), every one awaiting a human outcome", "Watch page"),
    _p("results.watch.task_expectation", "Task expectation: {value}", "Watch page"),
    _p("results.watch.heading.coverage", "Dataset coverage", "Watch page"),
    _p("results.watch.coverage", "{dataset} {cohort}: individual status {status} ({reason})", "Watch page"),
    _p("results.watch.heading.model_match", "Model match", "Watch page"),
    _p("results.watch.model_match", "Model match is {status} ({reason}).", "Watch page"),
    _p("results.watch.heading.constructed", "Constructed examples (not observed from any person)", "Watch page"),
    _p("results.watch.observation", "{kind}: task expectation {expectation}", "Watch page"),
    _p("results.watch.heading.limits", "Limits", "Watch page"),
    _p("results.title.heldout", "Held-out result", "Page title"),
    _p("results.pending.heldout", "the held-out run is pending", "Held-out page, pending state"),
    _p("results.heldout.intro", "The engine ran once per frozen configuration on held-out cases it never saw during development. Only figures and counts are shown here.", "Held-out page"),
    _p("results.heldout.configuration", "Configuration: {name}", "Held-out page"),
    _p("results.heldout.group", "{group}: {cases} cases, macro-F1 {macro_f1}", "Held-out page"),
    _p("results.heldout.group_small", "{group}: {cases} cases, fewer than five, so not used for any claim", "Held-out page"),
    _p("results.heldout.incomplete", "Incomplete: the {name} configuration is not shown because its result is pending or failed a check.", "Held-out page"),    _p("results.title.outcome", "Record a flag outcome", "Page title"),
    _p("results.title.feedback", "Feedback on the tool", "Page title"),
    _p("results.title.rule_review", "Rule review", "Page title"),
    _p("results.watch.record_outcome", "Record outcome", "Watch page"),
    _p("results.outcome.legend", "What did the human investigation find?", "Outcome form"),
    _p("results.outcome.choice.under_investigation", "Under investigation", "Outcome form"),
    _p("results.outcome.choice.concern_supported", "Concern supported", "Outcome form"),
    _p("results.outcome.choice.concern_not_supported", "Concern not supported: the tool was wrong here", "Outcome form"),
    _p("results.outcome.reason", "Written reason (required for a final outcome)", "Outcome form"),
    _p("results.outcome.feedback_legend", "Where did the tool go wrong?", "Outcome form, feedback box"),
    _p("results.outcome.case_type", "What happened", "Outcome form, feedback box"),
    _p("results.outcome.reason_category", "Reason", "Outcome form, feedback box"),
    _p("results.outcome.note", "Note (optional)", "Outcome form, feedback box"),
    _p("results.outcome.submit", "Save outcome", "Outcome form"),
    _p("results.outcome.saved", "Saved: {count} record(s). A concern-supported outcome is not a finding of AI use; that is a separate documented human finding.", "Outcome form"),
    _p("results.outcome.not_saved", "Not everything was saved. Nothing was overwritten. Submit the same form again to save the rest.", "Outcome form"),
    _p("results.outcome.unsaved_item", "Not saved yet: record {ref}", "Outcome form"),
    _p("results.outcome.no_store", "Recording is off: no protected store is configured, so nothing can be saved or listed.", "Outcome form and feedback pages"),
    _p("results.pending.feedback", "no feedback has been recorded yet", "Feedback page, pending state"),
    _p("results.feedback.column.evidence", "Evidence", "Feedback page"),
    _p("results.feedback.column.signal", "Signal", "Feedback page"),
    _p("results.feedback.column.reviewer", "Reviewer code", "Feedback page"),
    _p("results.case_type.accurate_event_legitimate_explanation", "Accurate event with a legitimate explanation", "Feedback"),
    _p("results.case_type.inappropriate_interpretation", "The event was interpreted wrongly", "Feedback"),
    _p("results.case_type.incorrectly_recorded_or_attributed", "The event was recorded or attributed wrongly", "Feedback"),
    _p("results.case_type.cannot_assess_missing_context", "Cannot be assessed: context is missing", "Feedback"),
    _p("results.reason_category.permitted_reference_material", "Permitted reference material", "Feedback"),
    _p("results.reason_category.assistive_input", "Assistive input", "Feedback"),
    _p("results.reason_category.reading_instructions", "Reading the instructions", "Feedback"),
    _p("results.reason_category.task_design", "Task design", "Feedback"),
    _p("results.reason_category.collector_fault", "Fault in the platform or the collector", "Feedback"),
    _p("results.reason_category.other", "Other", "Feedback"),
    _p("results.rules.heading.feedback", "Feedback counts by signal, project and task type", "Rule review"),
    _p("results.rules.heading.proposals", "Rule proposals", "Rule review"),
    _p("results.rules.status", "Approved {approved}, not approved {not_approved}, still proposed {proposed}", "Rule review"),
    _p("results.rules.heading.use", "Rule use", "Rule review"),
    _p("results.rules.use_unavailable", "Unavailable: no rule-use record exists yet. Feedback and proposals are never counted as rule use.", "Rule review"),
)

RESULTS_CATALOGUE = Catalogue(ENTRIES)
DEV_RESULTS_CATALOGUE = Catalogue(ENTRIES, allow_blocked=True)
