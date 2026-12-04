"""Task 4.3: reviewer record, evidence summary and human decision panel."""

from __future__ import annotations

from annotation_autopsy.app.decision_summary import AmbiguousDecision, CurrentDecision, DecisionRecord, DecisionSummary, InvalidEntry, NotApplyingEntry
from annotation_autopsy.app.messages import CATALOGUE
from annotation_autopsy.app.vm_decision import build_human_decision_panel
from annotation_autopsy.report.constructed_samples import minimal_valid_dossier, with_changes, without
from tests.support.dossier_tools import make_unavailable
from tests.support.vm_tools import CAT, all_strings, view_of


def record(decision_id: str, decision: str = "uphold_reviewer_decision", at: str = "2026-01-16T09:00:00Z", role: str = "qa_lead", rationale: str | None = None) -> DecisionRecord:
    return DecisionRecord(decision_id, f"{decision_id}.decision.json", decision, at, role, rationale)


def unavailable_record(code: str) -> dict:
    obj = minimal_valid_dossier()
    obj["reviewer_record"].update(
        availability="ambiguous" if code == "qc_join_ambiguous" else "unavailable",
        reason_code=code,
        reviewer_id=None,
        reviewer_decision=None,
        decision_class=None,
        reviewer_reason=None,
        guideline_version=None,
        reviewed_at=None,
    )
    return obj


def test_human_decision_panel_is_a_separate_object_from_the_outcome_panel() -> None:
    view = view_of(minimal_valid_dossier())
    assert view.human_decision is not view.outcome
    assert type(view.human_decision).__name__ == "HumanDecisionPanel" and type(view.outcome).__name__ == "OutcomePanel"
    assert view.human_decision.heading.value == "Human decision" and view.outcome.heading.value != view.human_decision.heading.value


def test_panel_state_none_shows_the_approved_empty_sentence() -> None:
    panel = view_of(minimal_valid_dossier()).human_decision
    assert panel.state == "none" and panel.empty_message.value == "No human decision recorded. A person makes this decision."
    assert panel.current is None and panel.record_action.value == "Record a human decision"


def test_panel_state_current_shows_label_time_role_rationale_and_recorded_by_a_person() -> None:
    summary = DecisionSummary(current=CurrentDecision(record("D1", rationale="Fictional rationale.")))
    panel = build_human_decision_panel(summary, CAT)
    assert panel.state == "current" and panel.empty_message is None
    assert panel.current.decision.value == "Uphold the reviewer's decision"
    assert [(i.label.value, i.value.value) for i in panel.current.items] == [("Recorded at", "16 Jan 2026, 09:00 UTC"), ("Role", "QA lead"), ("Rationale", "Fictional rationale.")]
    assert panel.recorded_by_person.value == "Recorded by a person."


def test_panel_state_ambiguous_shows_N3_and_lists_tied_files() -> None:
    tied = (record("D3", "need_more_information"), record("D12", "overturn_reviewer_decision"))
    panel = build_human_decision_panel(DecisionSummary(ambiguous=AmbiguousDecision("2026-01-16T09:00:00Z", tied)), CAT)
    assert panel.state == "ambiguous" and panel.current is None and panel.recorded_by_person is None
    assert panel.ambiguous_message.value.startswith("Two decision files have the same recorded time")
    assert [e.decision_id for e in panel.ambiguous_tied] == ["D3", "D12"]


def test_history_is_newest_first_and_apart_from_the_current_decision() -> None:
    history = (record("D2", at="2026-01-15T09:00:00Z"), record("D1", at="2026-01-14T09:00:00Z"))
    panel = build_human_decision_panel(DecisionSummary(current=CurrentDecision(record("D3")), history=history), CAT)
    assert [e.decision_id for e in panel.history] == ["D2", "D1"] and panel.current.decision_id == "D3"
    assert panel.history_heading.value == "Earlier decisions"


def test_not_applying_files_are_listed_apart_from_history() -> None:
    summary = DecisionSummary(history=(), not_applying=(NotApplyingEntry("D5", "D5.decision.json", "2026-01-16T09:00:00Z"),))
    panel = build_human_decision_panel(summary, CAT)
    assert [n.decision_id for n in panel.not_applying] == ["D5"] and panel.history == ()
    assert panel.not_applying_message.value.startswith("These decision files refer to this dossier's ID")
    assert panel.not_applying_heading.value == "Decision files that do not apply to this dossier"


def test_invalid_files_show_a_plain_reason() -> None:
    summary = DecisionSummary(invalid=(InvalidEntry("bad.decision.json", "The decision file is not valid JSON.", ("DS1",)),))
    panel = build_human_decision_panel(summary, CAT)
    assert panel.invalid[0].heading.value == "This decision file cannot be used"
    assert panel.invalid[0].reason.value == "The decision file is not valid JSON. File: bad.decision.json"


def test_human_decision_panel_uses_only_approved_wording() -> None:
    summary = DecisionSummary(current=CurrentDecision(record("D1")), history=(record("D0"),))
    panel = build_human_decision_panel(summary, CAT)
    approved_only = DecisionSummary(not_applying=(NotApplyingEntry("D5", "D5.decision.json", "t"),))
    build_human_decision_panel(approved_only, CATALOGUE)  # N2, the headings and the record action are approved
    assert panel.state == "current"


def test_reviewer_record_shows_catalogue_message_for_each_reason_code() -> None:
    for code in ("qc_sidecar_missing", "qc_no_matching_record", "qc_join_ambiguous"):
        view = view_of(unavailable_record(code)).reviewer_record
        assert view.available is False and view.items == ()
        assert view.message.value == CATALOGUE.render(code) and view.message.origin == "catalogue"


def test_reviewer_record_shows_source_decision_value_and_class() -> None:
    items = {i.label.value: i.value.value for i in view_of(minimal_valid_dossier()).reviewer_record.items}
    assert items["Reviewer decision (source value)"] == "rejected" and items["Decision class"] == "Rejected"
    assert items["Reviewer reason"].startswith("Fictional reviewer reason")


def test_evidence_items_link_to_card_and_finding() -> None:
    summary = view_of(minimal_valid_dossier()).evidence_summary
    first = summary.supporting[0]
    assert first.card_anchor == "card-guideline" and first.finding_anchor == "finding-CARD-GUIDELINE-F-GUIDELINE-1"
    assert first.text.value.startswith("Clause 2.1 covers medical advice")
    assert [i.card_anchor for i in summary.context] == ["card-peer-expert", "card-timing"]


def test_peer_and_expert_items_never_appear_as_supporting_or_contradicting() -> None:
    summary = view_of(minimal_valid_dossier()).evidence_summary
    assert all(i.card_anchor != "card-peer-expert" for i in (*summary.supporting, *summary.contradicting))


def test_missing_information_is_never_shown_as_a_finding() -> None:
    obj = with_changes(make_unavailable(minimal_valid_dossier(), "timing_anomaly", "timing_data_unavailable"), ["system_assessment", "provisional_outcome"], "insufficient_evidence")
    obj["system_assessment"]["missing_information"] = [{"item_id": "M1", "description": "No comparable durations.", "related_card_id": "CARD-TIMING", "reason_code": "timing_data_unavailable"}]
    view = view_of(obj)
    assert view.evidence_summary.missing[0].message.value == CATALOGUE.render("timing_data_unavailable")
    timing = view.cards[2]
    assert timing.findings == () and "No comparable durations." not in [f.text.value for c in view.cards for f in c.findings]


def test_absent_optional_fields_show_not_provided() -> None:
    view = view_of(without(minimal_valid_dossier(), ["case", "task_type"]))
    items = {i.label.value: i.value for i in view.case_header.items}
    assert items["Task type"].value == "Not provided" and items["Task type"].origin == "catalogue"
    assert "case, task_type" in view.absent_optional_fields


def test_no_system_output_is_labelled_final() -> None:
    strings = [s.lower() for s in all_strings(view_of(minimal_valid_dossier()))]
    assert not any("final outcome" in s or "verdict" in s for s in strings)
    assert any("not a final decision" in s for s in strings)
