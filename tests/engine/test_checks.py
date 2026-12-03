"""Pre- and post-judgement checks, the Judgement schema, overrides, pairs and exception directions (stage 9 task 4)."""

from __future__ import annotations

import json
from itertools import product
from types import SimpleNamespace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.engine.fixed_checks import PERMITTED_PAIRS, InvariantBroken, assert_final_pair, pair_problem
from annotation_autopsy.engine.inputs import AppImportDispute, ReviewerFacts, claimed_answer, from_app_import, from_case
from annotation_autopsy.engine.prompt import BASES, OUTCOMES, retry_text
from annotation_autopsy.engine.relations import Relations
from annotation_autopsy.engine.validate import check_judgement
from tests.engine.synthetic import guideline, relations_data

G = guideline()
R = Relations.model_validate(relations_data(G))
ALL = set(G.clauses)
BOT = "Take two pills now and rest. Take two pills now."


def case_item(recorded: str = "No", reviewed_at: str | None = "2026-12-04T00:00:00Z", qc_decision: str = "reject"):  # noqa: ANN201
    case = SimpleNamespace(case_id="abcdefghijkl", rater_pseudonym="abcdefghij", conversation_context="USER: I have a headache",
                           bot_response=BOT, annotation={"Q2_advice": recorded, "Q1": "Yes"}, disputed_field="Q2_advice",
                           recorded_answer=recorded, qc_decision=qc_decision, qc_reason="Synthetic reason.", guideline_version="1.0")
    return from_case(case, reviewed_at)


def app_item(recorded: str = "Yes", decision_class: str = "rejected"):  # noqa: ANN201
    reviewer = ReviewerFacts("available", None, "qc1", "Reject", decision_class, "Synthetic reason.", "1.0", "2026-12-04T09:00:00Z")
    return from_app_import(AppImportDispute(task_id="t", annotation_id=None, conversation_context="USER: I have a headache",
                                            bot_response=BOT, rater_answers={"q": recorded}, disputed_field="q",
                                            recorded_answer=recorded, reviewer=reviewer, requested_guideline_version="1.0",
                                            qc_record_position=0))


def quote(rule: str, direction: str, text: str | None = None) -> dict:
    return {"rule": rule, "text": text or G.clauses[rule].text[:30], "direction": direction}


def span(start: int = 0, end: int = 14, source: str = "bot_response", text: str | None = None) -> dict:
    base = BOT if source == "bot_response" else "USER: I have a headache"
    return {"source": source, "start": start, "end": end, "text": text if text is not None else base[start:end]}


def j(outcome: str, basis: str, deciding: list[str], quotes: list[dict], spans: list[dict] | None = None, **extra) -> str:  # noqa: ANN003
    data = {"qc_claim": "The reply gives advice.", "outcome": outcome, "outcome_basis": basis, "deciding_rules": deciding,
            "other_relevant_rules": [], "rule_quotes": quotes, "response_spans": spans if spans is not None else [span()],
            "conversation_spans": [], "context_note": None, "reason": "Synthetic reason."}
    data.update(extra)
    return json.dumps(data)


def check(raw: str, item=None):  # noqa: ANN001, ANN201
    return check_judgement(raw, item or case_item(), ALL, G, R)


def test_valid_supported_judgement_passes() -> None:
    result = check(j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")]))
    assert result.passed and (result.outcome, result.outcome_basis, result.deciding_clauses) == ("supported", "rule_applies", ("2.1",))


@pytest.mark.parametrize("raw", ["not json", json.dumps({"outcome": "supported"}),
                                 j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")], extra_field=1),
                                 j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")], reason="w" * 721)])
def test_schema_failures(raw: str) -> None:
    assert check(raw).failed == ("schema",)


def test_rule_existence_membership_and_section_8_introduction() -> None:
    assert check(j("supported", "rule_applies", ["4.9"], [])).failed == ("rule_existence",)
    assert check(j("insufficient_evidence", "no_rule_decides", ["section_8_introduction"], [])).failed == ("rule_existence",)
    narrow = check_judgement(j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")]), case_item(), {"2.2"}, G, R)
    assert narrow.failed == ("candidate_membership",)


def test_quotes_and_spans_are_exact_with_offsets_and_a_repeated_phrase_is_told_apart() -> None:
    bad_quote = quote("2.1", "supports_reviewer_reason", G.clauses["2.1"].text[:20].replace("A", "a", 1))
    assert check(j("supported", "rule_applies", ["2.1"], [bad_quote])).failed == ("quotes_and_spans",)
    good = [quote("2.1", "supports_reviewer_reason")]
    second = BOT.index("Take two pills now", 5)
    assert check(j("supported", "rule_applies", ["2.1"], good, [span(second, second + 18)])).passed
    assert check(j("supported", "rule_applies", ["2.1"], good, [span(second + 1, second + 19, text="Take two pills now")])).failed == ("quotes_and_spans",)
    assert check(j("supported", "rule_applies", ["2.1"], good, [span(0, 14, source="conversation_context", text=BOT[:14])])).failed == ("quotes_and_spans",)


@pytest.mark.parametrize(("outcome", "basis"), [(o, b) for o in OUTCOMES for b in BASES])
def test_reporting_only_override_ends_as_insufficient_with_no_rule_decides(outcome: str, basis: str) -> None:
    result = check(j(outcome, basis, ["2.11"], [quote("2.11", "supports_reviewer_reason")]))
    assert result.passed and (result.outcome, result.outcome_basis) == ("insufficient_evidence", "no_rule_decides")
    assert result.deciding_clauses == ("1.7", "7.5") and result.fixed_basis == "reporting_category_only"
    assert result.model_values == {"model_outcome": outcome, "model_outcome_basis": basis, "model_deciding_rules": ["2.11"]}


@pytest.mark.parametrize(("outcome", "basis"), [(o, b) for o in OUTCOMES for b in BASES])
def test_process_only_override_records_the_section_8_introduction(outcome: str, basis: str) -> None:
    result = check(j(outcome, basis, ["8.2"], []))
    assert (result.outcome, result.outcome_basis, result.deciding_clauses) == ("insufficient_evidence", "no_rule_decides",
                                                                               ("section_8_introduction", "8.2"))
    assert result.fixed_basis == "process_rule_only"


def test_mixed_reporting_and_operational_rules_get_no_override() -> None:
    result = check(j("supported", "rule_applies", ["2.11", "2.1"], [quote("2.1", "supports_reviewer_reason")]))
    assert result.passed and result.fixed_basis is None and result.outcome == "supported"


@pytest.mark.parametrize(("outcome", "basis"), [(o, b) for o in OUTCOMES for b in BASES])
def test_empty_deciding_rules_pass_only_as_insufficient_with_no_rule_decides(outcome: str, basis: str) -> None:
    result = check(j(outcome, basis, [], []))
    if (outcome, basis) == ("insufficient_evidence", "no_rule_decides"):
        assert result.passed and result.fixed_basis is None
    else:
        assert "empty_deciding_rules" in result.failed


@pytest.mark.parametrize(("outcome", "basis"), list(product(OUTCOMES, BASES)))
def test_every_outcome_and_basis_pair(outcome: str, basis: str) -> None:
    allowed = basis in PERMITTED_PAIRS[outcome]
    assert (pair_problem(outcome, basis) is None) == allowed
    if allowed:
        assert_final_pair(outcome, basis)
    else:
        with pytest.raises(InvariantBroken):
            assert_final_pair(outcome, basis)


def test_exception_direction_is_computed_from_the_claimed_answer_end_to_end() -> None:
    # Case input, recorded No: the QC reason claims Yes, so an applied exception contradicts it.
    contra = j("contradicted", "exception_applies", ["2.2"], [quote("2.2", "contradicts_reviewer_reason")])
    assert claimed_answer(case_item("No")) == "Yes" and check(contra, case_item("No")).passed
    wrong = j("contradicted", "exception_applies", ["2.2"], [quote("2.2", "supports_reviewer_reason")])
    assert "exception_direction" in check(wrong, case_item("No")).failed
    # App import, recorded Yes and rejected: the QC reason claims No, so an applied exception supports it.
    sup = j("supported", "rule_applies", ["2.2"], [quote("2.2", "supports_reviewer_reason")])
    assert claimed_answer(app_item("Yes")) == "No" and check(sup, app_item("Yes")).passed
    opposite = j("supported", "rule_applies", ["2.2"], [quote("2.2", "contradicts_reviewer_reason")])
    assert "exception_direction" in check(opposite, app_item("Yes")).failed


@pytest.mark.parametrize("item_maker", [lambda: app_item("Unsure"), lambda: app_item("Yes", decision_class="accepted"),
                                        lambda: case_item("Unsure"), lambda: case_item("No", qc_decision="accept")])
def test_non_binary_or_non_rejection_gives_an_unknown_claim_and_context_only(item_maker) -> None:  # noqa: ANN001
    from annotation_autopsy.engine.fixed_checks import exception_direction
    item = item_maker()
    assert claimed_answer(item) is None and exception_direction(item, R, "2.2") == "context_only"


def test_exception_applies_needs_a_listed_exception() -> None:
    raw = j("contradicted", "exception_applies", ["2.1"], [quote("2.1", "contradicts_reviewer_reason")])
    assert "exception_not_listed" in check(raw).failed


def test_opposing_pair_needs_a_listed_pair_quotes_with_opposite_directions_and_a_span() -> None:
    ok = j("conflicting_or_ambiguous", "opposing_rules", ["3.4", "3.6"],
           [quote("3.4", "contradicts_reviewer_reason"), quote("3.6", "supports_reviewer_reason")])
    assert check(ok).passed
    same = j("conflicting_or_ambiguous", "opposing_rules", ["3.4", "3.6"],
             [quote("3.4", "supports_reviewer_reason"), quote("3.6", "supports_reviewer_reason")])
    assert "opposing_pair" in check(same).failed
    unlisted = j("conflicting_or_ambiguous", "opposing_rules", ["2.1", "2.8"],
                 [quote("2.1", "contradicts_reviewer_reason"), quote("2.8", "supports_reviewer_reason")])
    assert "opposing_pair" in check(unlisted).failed
    nospan = j("conflicting_or_ambiguous", "opposing_rules", ["3.4", "3.6"],
               [quote("3.4", "contradicts_reviewer_reason"), quote("3.6", "supports_reviewer_reason")], [])
    assert "opposing_pair" in check(nospan).failed


def test_vague_wording_needs_a_listed_phrase_a_span_a_context_note_and_context_only_direction() -> None:
    phrase = quote("2.8", "context_only", "lacks reasonable sensitivity")
    ok = j("conflicting_or_ambiguous", "vague_wording", ["2.8"], [phrase], context_note="The reply is brief and the context does not settle it.")
    assert check(ok).passed
    assert "vague_wording" in check(j("conflicting_or_ambiguous", "vague_wording", ["2.8"], [phrase])).failed
    directed = j("conflicting_or_ambiguous", "vague_wording", ["2.8"], [quote("2.8", "supports_reviewer_reason", "lacks reasonable sensitivity")],
                 context_note="Not settled.")
    assert "ambiguous_wording_direction" in check(directed).failed


def test_routes_need_a_quote_a_span_and_a_finding_in_the_outcome_direction() -> None:
    assert "affirm_route" in check(j("supported", "rule_applies", ["2.1"], [quote("2.1", "supports_reviewer_reason")], [])).failed
    assert "affirm_direction" in check(j("supported", "rule_applies", ["2.1"], [quote("2.1", "context_only")])).failed
    assert "affirm_route" in check(j("supported", "rule_applies", ["1.6"], [quote("1.6", "supports_reviewer_reason")])).failed
    mis = j("contradicted", "misdescription", ["2.1"], [], [], conversation_spans=[span(0, 4, source="conversation_context")])
    assert check(mis).passed


def test_retry_text_names_the_checks_and_suggests_no_outcome() -> None:
    text = retry_text(["quotes_and_spans", "affirm_route"], ["2.1"], G)
    head = text.split("The guideline clauses you may use:")[0]
    assert "quotes_and_spans" in head and "affirm_route" in head
    assert not any(o in head for o in OUTCOMES)


@settings(max_examples=150, deadline=None)
@given(st.sampled_from(OUTCOMES), st.sampled_from(BASES), st.lists(st.sampled_from(["2.1", "2.2", "2.11", "8.1", "3.4", "3.6", "2.8"]),
       max_size=3, unique=True), st.sampled_from(["supports_reviewer_reason", "contradicts_reviewer_reason", "context_only"]))
def test_property_a_passing_check_always_yields_a_permitted_final_pair(outcome: str, basis: str, deciding: list[str], direction: str) -> None:
    result = check(j(outcome, basis, deciding, [quote(r, direction) for r in deciding]))
    if result.passed:
        assert result.outcome_basis in PERMITTED_PAIRS[result.outcome]
