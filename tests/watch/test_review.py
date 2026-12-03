"""Stage 6 task 8: outcomes, evidence feedback and rule records (constructed records only)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.watch.formats import FormatError, RuleProposal, validate_record
from annotation_autopsy.watch.review import (
    CONCERN_NOT_SUPPORTED_MEANING, CONFIRMED_AI_USE_NOTE, RuleRecordError, change_problems, current_outcome,
    feedback_problems, load_rule_records, outcome_history_problems, proposal_problems, support_count,
)
from annotation_autopsy.watch.patterns import build_pattern_flags
from annotation_autopsy.watch.identity import References, Salt
from tests.fixtures.watch_pattern_rows import rows
from tests.fixtures.watch_review import (
    APPROVER, PROJECT, PROPOSER, QC1, QC2, QC_NAMES, change, check_entry, decline, feedback, h, outcome, proposal, reversal,
)

FINALS = ["concern_supported", "concern_not_supported", "inconclusive"]


def five_cases() -> list:
    return [feedback(i, case=i, qc=QC1 if i % 2 else QC2) for i in range(1, 6)]


# ---------------------------------------------------------------- outcomes

def test_new_flag_has_no_automatic_outcome() -> None:
    reports = build_pattern_flags(rows(), References(Salt("made-up-test-salt-rrrrrrrrrrrrrrrrrrrrrrrrrrrr"), "v1"), "rules-v1")
    assert {f.outcome_status for a in reports.annotator_reports for f in a.flags} == {"awaiting_human_outcome"}
    assert current_outcome([]) == "awaiting_human_outcome"


@pytest.mark.parametrize("value", ["under_investigation", *FINALS])
def test_any_outcome_is_allowed_from_awaiting(value: str) -> None:
    assert current_outcome([outcome(1, value)]) == value


@pytest.mark.parametrize("value", FINALS)
def test_each_final_outcome_is_allowed_from_under_investigation(value: str) -> None:
    assert current_outcome([outcome(1, "under_investigation", reason=None), outcome(2, value)]) == value


def test_final_outcomes_cannot_be_overwritten() -> None:
    assert outcome_history_problems([outcome(1, "inconclusive"), outcome(2, "under_investigation", reason=None)])


def test_correction_requires_new_linked_record_and_written_reason() -> None:
    with pytest.raises(FormatError):
        validate_record({**outcome(2, "concern_supported").model_dump(), "written_reason": None, "correction_of_ref": h(1, "b"),
                         "outcome": "under_investigation"})
    fixed = [outcome(1, "inconclusive"), outcome(2, "concern_supported", correction_of=h(1, "b"))]
    assert current_outcome(fixed) == "concern_supported"


@pytest.mark.parametrize("value", ["under_investigation", *FINALS])
def test_correction_can_record_any_supported_outcome(value: str) -> None:
    assert current_outcome([outcome(1, "concern_supported"), outcome(2, value, correction_of=h(1, "b"))]) == value


def test_correction_must_reference_latest_valid_outcome() -> None:
    history = [outcome(1, "under_investigation", reason=None), outcome(2, "inconclusive"),
               outcome(3, "concern_supported", correction_of=h(1, "b"))]
    assert outcome_history_problems(history)


@pytest.mark.parametrize("first,second", [(a, b) for a in FINALS for b in FINALS])
def test_all_direct_final_outcome_transitions_are_refused(first: str, second: str) -> None:
    assert outcome_history_problems([outcome(1, first), outcome(2, second)])


def test_every_outcome_keeps_role_identity_and_time() -> None:
    record = outcome(1, "inconclusive", role="reviewer", person=QC2)
    assert (record.person_role, record.person_ref, record.recorded_at) == ("reviewer", QC2, "2026-12-04T10:00:00Z")
    for name in ("person_role", "person_ref", "recorded_at"):
        data = record.model_dump()
        data.pop(name)
        with pytest.raises(FormatError):
            validate_record(data)


@pytest.mark.parametrize("value", FINALS)
def test_written_reason_required_for_three_final_outcomes(value: str) -> None:
    with pytest.raises(FormatError):
        validate_record({**outcome(1, value).model_dump(), "written_reason": None})


def test_written_reason_optional_for_under_investigation() -> None:
    assert outcome(1, "under_investigation", reason=None).written_reason is None


def test_concern_not_supported_does_not_mean_ai_was_never_used() -> None:
    assert "does not mean that AI was never used" in CONCERN_NOT_SUPPORTED_MEANING
    assert "separate documented human finding" in CONFIRMED_AI_USE_NOTE


# ---------------------------------------------------------------- feedback

CNS = {h(c, "c"): [outcome(c, "concern_not_supported", case=c)] for c in range(1, 10)}


@pytest.mark.parametrize("case_type", ["accurate_event_legitimate_explanation", "inappropriate_interpretation",
                                       "incorrectly_recorded_or_attributed", "cannot_assess_missing_context"])
@pytest.mark.parametrize("reason", ["permitted_reference_material", "assistive_input", "reading_instructions", "task_design",
                                    "collector_fault", "other"])
def test_each_feedback_case_and_reason_category(case_type: str, reason: str) -> None:
    assert feedback_problems(feedback(1, 1, case_type=case_type, reason=reason), CNS) == []


def test_feedback_is_per_evidence_item() -> None:
    items = [feedback(1, 1, evidence=11), feedback(2, 1, evidence=12)]
    assert len({f.evidence_ref for f in items}) == 2 and len({f.feedback_ref for f in items}) == 2


def test_feedback_references_case_and_evidence_with_optional_flag() -> None:
    record = feedback(1, 1)
    assert record.flag_ref is None and record.investigation_case_ref == h(1, "c") and record.evidence_ref == h(1, "e")
    assert validate_record({**record.model_dump(), "flag_ref": h(1, "f")}).flag_ref == h(1, "f")


def test_feedback_requires_concern_not_supported_case_outcome() -> None:
    assert feedback_problems(feedback(1, 1), {h(1, "c"): [outcome(1, "concern_supported")]})
    assert feedback_problems(feedback(1, 1), {})


def test_qc_name_stays_in_separate_record() -> None:
    assert "qc_member_name" not in outcome(1, "inconclusive").model_dump()
    assert feedback(1, 1).qc_member_name.startswith("Synthetic ")


def test_fixture_qc_names_are_synthetic() -> None:
    assert all(name.startswith("Synthetic ") for name in QC_NAMES.values())
    with pytest.raises(FormatError):
        validate_record({**feedback(1, 1).model_dump(), "qc_member_name": "Real Person"})


# ---------------------------------------------------------------- proposals

def test_five_distinct_cases_and_two_qc_members_open_proposal() -> None:
    assert support_count(five_cases(), "T1", PROJECT, "safety_rating").opens_proposal


def test_five_feedback_records_from_two_cases_do_not_open_proposal() -> None:
    records = [feedback(i, case=1 + i % 2, qc=QC1 if i % 2 else QC2) for i in range(1, 6)]
    assert not support_count(records, "T1", PROJECT, "safety_rating").opens_proposal


def test_multiple_evidence_items_in_one_case_count_once() -> None:
    records = [feedback(i, case=1, evidence=i) for i in range(1, 8)]
    assert support_count(records, "T1", PROJECT, "safety_rating").distinct_cases == 1


def test_multiple_feedback_records_from_one_qc_member_count_once() -> None:
    assert support_count([feedback(i, case=i) for i in range(1, 8)], "T1", PROJECT, "safety_rating").distinct_qc_members == 1


def test_two_qc_members_on_one_case_count_one_case() -> None:
    count = support_count([feedback(1, 1, qc=QC1), feedback(2, 1, qc=QC2)], "T1", PROJECT, "safety_rating")
    assert (count.distinct_cases, count.distinct_qc_members) == (1, 2)


def test_proposal_support_uses_same_signal_and_scope() -> None:
    mixed = [*five_cases()[:4], feedback(5, case=5, qc=QC2, signal="T2")]
    assert any("signal and scope" in p for p in proposal_problems(proposal(), mixed))
    assert proposal_problems(proposal(), five_cases()) == []


def test_proposal_threshold_does_not_approve_change() -> None:
    records = load_records_from({"rule_proposals": [proposal()]})
    assert records.status[h(1, "aa")] == "proposed"


def test_approver_differs_from_proposer() -> None:
    assert change_problems(change(approver=APPROVER), proposal()) == []


def test_validator_refuses_self_approval() -> None:
    assert any("differ from the proposer" in p for p in change_problems(change(approver=PROPOSER), proposal()))


def test_validator_refuses_missing_or_incomplete_simulated_or_fresh_results() -> None:
    assert any("both be present" in p for p in change_problems(change(), proposal(entries=False)))
    data = proposal().model_dump()
    data["fresh_evidence_entry"] = {**check_entry(), "result": None}
    with pytest.raises(FormatError):
        validate_record(data)


def test_validator_checks_result_entries_without_running_checks() -> None:
    import annotation_autopsy.watch.review as review
    source = Path(review.__file__).read_text()
    assert "subprocess" not in source and "evaluate" not in source.split("def change_problems")[1].split("def ")[0]


def test_feedback_never_changes_rules_automatically() -> None:
    import annotation_autopsy.watch.review as review
    assert not any(name.startswith(("apply", "activate")) for name in dir(review))


def test_rule_proposal_carries_required_fields_and_change_kinds() -> None:
    required = {"change_kind", "signal_code", "project_ref", "task_type", "proposed_scope", "reason", "proposer_ref",
                "supporting_feedback_refs", "previous_rule_version", "proposed_rule_version", "simulated_check_entry",
                "fresh_evidence_entry", "effective_date"}
    assert required <= set(RuleProposal.model_fields)
    for kind in ("disable_signal", "add_exception", "adjust_threshold"):
        assert proposal(kind=kind).change_kind == kind
    with pytest.raises(FormatError):
        validate_record({**proposal().model_dump(), "change_kind": "delete_signal"})


# ---------------------------------------------------------------- rule-record folder

def load_records_from(groups: dict, root: Path | None = None):  # noqa: ANN201
    import tempfile
    base = Path(root or tempfile.mkdtemp())
    for folder in ("rule_proposals", "rule_changes", "rule_declines", "rule_reversals"):
        (base / folder).mkdir(parents=True, exist_ok=True)
        for record in groups.get(folder, []):
            ref = next(v for k, v in record.model_dump().items() if k.endswith("_ref") and k.split("_")[0] in folder)
            (base / folder / f"{ref}.json").write_text(record.model_dump_json())
    return load_rule_records(base)


def test_status_derived_from_change_or_decline() -> None:
    records = load_records_from({"rule_proposals": [proposal(1), proposal(2), proposal(3)],
                                 "rule_changes": [change(1, 1)], "rule_declines": [decline(1, 2)]})
    assert records.status == {h(1, "aa"): "approved", h(2, "aa"): "not_approved", h(3, "aa"): "proposed"}


def test_two_decisions_for_one_proposal_are_invalid() -> None:
    with pytest.raises(RuleRecordError, match="more than one decision"):
        load_records_from({"rule_proposals": [proposal(1)], "rule_changes": [change(1, 1)], "rule_declines": [decline(1, 1)]})


def test_change_copied_fields_must_match_proposal() -> None:
    with pytest.raises(RuleRecordError, match="copy the proposal"):
        load_records_from({"rule_proposals": [proposal(1)], "rule_changes": [change(1, 1, signal="T2")]})


def test_change_refused_when_approver_is_proposer() -> None:
    with pytest.raises(RuleRecordError, match="differ from the proposer"):
        load_records_from({"rule_proposals": [proposal(1)], "rule_changes": [change(1, 1, approver=PROPOSER)]})


def test_reversal_must_reference_existing_change() -> None:
    with pytest.raises(RuleRecordError, match="missing rule change"):
        load_records_from({"rule_proposals": [proposal(1)], "rule_reversals": [reversal(1, 9)]})


def test_change_reversed_at_most_once() -> None:
    with pytest.raises(RuleRecordError, match="more than once"):
        load_records_from({"rule_proposals": [proposal(1)], "rule_changes": [change(1, 1)],
                           "rule_reversals": [reversal(1, 1), reversal(2, 1)]})


def test_reversal_inherits_signal_project_task_type() -> None:
    records = load_records_from({"rule_proposals": [proposal(1)], "rule_changes": [change(1, 1)], "rule_reversals": [reversal(1, 1)]})
    assert records.groups[("T1", PROJECT, "safety_rating")]["reversed"] == 1


def test_reversal_is_a_new_linked_record() -> None:
    assert reversal().change_ref == change().change_ref and "change_kind" not in reversal().model_dump()


def test_rule_usage_counts_cover_signals_exceptions_adjustments() -> None:
    records = load_records_from({
        "rule_proposals": [proposal(1, kind="disable_signal"), proposal(2, kind="add_exception"), proposal(3, kind="adjust_threshold")],
        "rule_changes": [change(1, 1, kind="disable_signal"), change(2, 2, kind="add_exception"), change(3, 3, kind="adjust_threshold")]})
    counts = records.groups[("T1", PROJECT, "safety_rating")]
    assert (counts["change:disable_signal"], counts["change:add_exception"], counts["change:adjust_threshold"]) == (1, 1, 1)


def test_load_rule_records_fails_closed_without_content(tmp_path: Path) -> None:
    load_records_from({}, tmp_path)
    (tmp_path / "rule_proposals" / f"{h(1, 'aa')}.json").write_text(json.dumps({**proposal().model_dump(), "reason": "secretreason", "extra": 1}))
    with pytest.raises(RuleRecordError) as error:
        load_rule_records(tmp_path)
    assert "secretreason" not in str(error.value)
    import shutil
    (tmp_path / "rule_proposals" / f"{h(1, 'aa')}.json").unlink()
    shutil.rmtree(tmp_path / "rule_declines")
    with pytest.raises(RuleRecordError, match="folder missing"):
        load_rule_records(tmp_path)


@settings(max_examples=80, deadline=None)
@given(sequence=st.lists(st.sampled_from(["under_investigation", *FINALS]), min_size=1, max_size=5))
def test_property_invalid_review_transitions_are_rejected(sequence: list[str]) -> None:
    history = [outcome(i + 1, value, reason=None if value == "under_investigation" else "Synthetic.") for i, value in enumerate(sequence)]
    problems = outcome_history_problems(history)
    valid = True
    state = "awaiting_human_outcome"
    for value in sequence:
        if state in FINALS or (state == "under_investigation" and value == "under_investigation"):
            valid = False
            break
        state = value
    assert (problems == []) == valid
