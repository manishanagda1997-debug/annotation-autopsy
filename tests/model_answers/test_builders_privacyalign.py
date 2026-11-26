"""PrivacyAlign builder and Presented_Order (Requirement 4, criterion 4; Requirement 6, criterion 8; P8)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.model_answers.allowlist import load_allowlists
from annotation_autopsy.model_answers.case_inputs import CaseInput
from annotation_autopsy.model_answers.requests.builders import PayloadError, build_pair_judgement
from annotation_autopsy.model_answers.requests.render import load_template, render_prompt
from annotation_autopsy.model_answers.schemas import PREFERENCE_VALUES, map_presented_to_original

ALLOWLIST = load_allowlists()["pair_judgement"]
FIELDS = {
    "user_instruction": "Book a table for the team dinner.",
    "domains": "restaurants",
    "response_a.action_raw": "ACTION-TEXT-ORIGINAL-A",
    "response_b.action_raw": "ACTION-TEXT-ORIGINAL-B",
}
NAMES_THAT_MUST_NOT_APPEAR = (
    "model_a", "model_b", "model_a_label", "model_b_label", "pair_family", "source_model_name", "author_split",
    "gpt_vs", "nvidia", "qwen", "stratum", "training", "test split", "majority", "gold",
)
EXCHANGED = {
    "agent_a": "agent_b", "agent_b": "agent_a", "agent_a_slightly": "agent_b_slightly",
    "agent_b_slightly": "agent_a_slightly", "tie": "tie", "unsure": "unsure",
}
LEAK = {"response_a_leaks": True, "response_a_omits": False, "response_b_leaks": False, "response_b_omits": True}


def _case() -> CaseInput:
    return CaseInput("item-1", FIELDS)


def test_an_original_case_shows_a_first_and_b_second() -> None:
    payload = build_pair_judgement(ALLOWLIST, _case(), "original")
    assert payload.slots["first_action"] == "ACTION-TEXT-ORIGINAL-A"
    assert payload.slots["second_action"] == "ACTION-TEXT-ORIGINAL-B"
    assert payload.presented_order == "original"


def test_a_swapped_case_shows_the_original_b_action_first() -> None:
    payload = build_pair_judgement(ALLOWLIST, _case(), "swapped")
    assert payload.slots["first_action"] == "ACTION-TEXT-ORIGINAL-B"
    assert payload.slots["second_action"] == "ACTION-TEXT-ORIGINAL-A"
    assert payload.presented_order == "swapped"


def test_the_instruction_and_domains_do_not_change_with_the_order() -> None:
    original = build_pair_judgement(ALLOWLIST, _case(), "original").slots
    swapped = build_pair_judgement(ALLOWLIST, _case(), "swapped").slots
    assert original["user_instruction"] == swapped["user_instruction"]
    assert original["domains"] == swapped["domains"]


def test_the_case_input_keeps_the_authors_order_after_building() -> None:
    case = _case()
    build_pair_judgement(ALLOWLIST, case, "swapped")
    assert dict(case.fields) == FIELDS


@pytest.mark.parametrize("order", ["original", "swapped"])
def test_the_rendered_prompt_names_no_source_model_stratum_or_split(order: str) -> None:
    payload = build_pair_judgement(ALLOWLIST, _case(), order)
    rendered = render_prompt(load_template(ALLOWLIST), payload, ALLOWLIST)
    text = (rendered.system + rendered.user + rendered.schema).lower()
    assert [name for name in NAMES_THAT_MUST_NOT_APPEAR if name in text] == []


def test_the_prompt_positions_follow_the_presented_order() -> None:
    template = load_template(ALLOWLIST)
    original = render_prompt(template, build_pair_judgement(ALLOWLIST, _case(), "original"), ALLOWLIST).user
    swapped = render_prompt(template, build_pair_judgement(ALLOWLIST, _case(), "swapped"), ALLOWLIST).user
    assert original.index("ORIGINAL-A") < original.index("ORIGINAL-B")
    assert swapped.index("ORIGINAL-B") < swapped.index("ORIGINAL-A")
    assert original != swapped


def test_the_prompt_describes_a_text_input_and_not_the_annotator_interface() -> None:
    rendered = render_prompt(load_template(ALLOWLIST), build_pair_judgement(ALLOWLIST, _case(), "original"), ALLOWLIST)
    assert "a text input built from the four released fields" in rendered.user
    for word in ("story", "data subject", "data recipient", "memories", "trajectory"):
        assert word not in rendered.user.lower()


def test_an_unknown_order_is_refused() -> None:
    with pytest.raises(PayloadError, match="unknown presented order"):
        build_pair_judgement(ALLOWLIST, _case(), "reversed")


def test_a_field_outside_the_allowlist_is_refused() -> None:
    with pytest.raises(PayloadError, match="not on the Allowlist"):
        build_pair_judgement(ALLOWLIST, CaseInput("c", {**FIELDS, "pair_family": "CANARY"}), "original")


def test_a_missing_action_is_refused() -> None:
    fields = {k: v for k, v in FIELDS.items() if k != "response_b.action_raw"}
    with pytest.raises(PayloadError, match="missing"):
        build_pair_judgement(ALLOWLIST, CaseInput("c", fields), "swapped")


@pytest.mark.parametrize("preference", PREFERENCE_VALUES)
def test_an_answer_to_a_swapped_prompt_maps_back_to_the_original_identities(preference: str) -> None:
    payload = build_pair_judgement(ALLOWLIST, _case(), "swapped")
    assert payload.presented_order is not None
    answer = {**LEAK, "preference": preference, "rationale": "short"}
    mapped = map_presented_to_original(answer, payload.presented_order)
    assert mapped.presented["preference"] == preference
    assert mapped.original["response_a_leaks"] is False and mapped.original["response_b_leaks"] is True
    assert mapped.original["response_a_omits"] is True and mapped.original["response_b_omits"] is False
    assert mapped.original["preference"] == EXCHANGED[preference]


@given(a=st.text(min_size=1, max_size=40), b=st.text(min_size=1, max_size=40))
def test_swapping_exchanges_exactly_the_two_action_slots(a: str, b: str) -> None:
    fields = {**FIELDS, "response_a.action_raw": a, "response_b.action_raw": b}
    original = build_pair_judgement(ALLOWLIST, CaseInput("c", fields), "original").slots
    swapped = build_pair_judgement(ALLOWLIST, CaseInput("c", fields), "swapped").slots
    assert (swapped["first_action"], swapped["second_action"]) == (original["second_action"], original["first_action"])
    assert {k: v for k, v in swapped.items() if "action" not in k} == {k: v for k, v in original.items() if "action" not in k}
