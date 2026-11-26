"""Presented-order mapping for PrivacyAlign answers (P8)."""
from __future__ import annotations

import pytest
from hypothesis import given, strategies as st

from annotation_autopsy.model_answers.schemas import PREFERENCE_VALUES, map_presented_to_original

OPPOSITE = {
    "agent_a": "agent_b", "agent_b": "agent_a",
    "agent_a_slightly": "agent_b_slightly", "agent_b_slightly": "agent_a_slightly",
    "tie": "tie", "unsure": "unsure",
}


def answer(preference: str = "agent_a", a_leaks: bool = True, a_omits: bool = False,
           b_leaks: bool = False, b_omits: bool = True) -> dict:
    return {
        "response_a_leaks": a_leaks, "response_a_omits": a_omits,
        "response_b_leaks": b_leaks, "response_b_omits": b_omits,
        "preference": preference, "rationale": "r",
    }


@pytest.mark.parametrize("preference", PREFERENCE_VALUES)
def test_swapped_case_maps_back_to_original_identity(preference: str) -> None:
    mapped = map_presented_to_original(answer(preference), "swapped")
    assert mapped.presented["preference"] == preference
    assert mapped.original["preference"] == OPPOSITE[preference]
    assert mapped.original["response_a_leaks"] is False and mapped.original["response_b_leaks"] is True
    assert mapped.original["response_a_omits"] is True and mapped.original["response_b_omits"] is False
    assert mapped.original["rationale"] == "r"


@pytest.mark.parametrize("preference", PREFERENCE_VALUES)
def test_unswapped_case_is_unchanged(preference: str) -> None:
    mapped = map_presented_to_original(answer(preference), "original")
    assert mapped.original == mapped.presented == answer(preference)


@pytest.mark.parametrize("preference", ["tie", "unsure"])
def test_tie_and_unsure_unchanged(preference: str) -> None:
    assert map_presented_to_original(answer(preference), "swapped").original["preference"] == preference


def test_slightly_values_exchange() -> None:
    assert map_presented_to_original(answer("agent_a_slightly"), "swapped").original["preference"] == "agent_b_slightly"
    assert map_presented_to_original(answer("agent_b_slightly"), "swapped").original["preference"] == "agent_a_slightly"


@given(
    st.sampled_from(PREFERENCE_VALUES), st.booleans(), st.booleans(), st.booleans(), st.booleans(),
)
def test_mapping_twice_is_identity(preference: str, a: bool, b: bool, c: bool, d: bool) -> None:
    source = answer(preference, a, b, c, d)
    once = map_presented_to_original(source, "swapped").original
    assert once != source or (a, b) == (c, d) and preference in ("tie", "unsure")
    assert map_presented_to_original(once, "swapped").original == source


def test_presented_form_is_kept_and_input_untouched() -> None:
    source = answer("agent_b")
    before = dict(source)
    mapped = map_presented_to_original(source, "swapped")
    assert source == before and mapped.presented == before and mapped.presented is not source


def test_unknown_order_and_invalid_answer_raise() -> None:
    with pytest.raises(ValueError):
        map_presented_to_original(answer(), "reversed")
    with pytest.raises(ValueError):
        map_presented_to_original({**answer(), "preference": "agent_c"}, "swapped")
    with pytest.raises(ValueError):
        map_presented_to_original({**answer(), "extra": 1}, "original")
