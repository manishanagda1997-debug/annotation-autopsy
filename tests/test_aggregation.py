"""Tests for the DICES aggregation rule. Hypothesis uses reproducible examples (derandomize=True)."""

from __future__ import annotations

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.reference.aggregation import AggregationError, aggregate_answers

valid = st.lists(st.sampled_from(["Yes", "No", "Unsure"]), min_size=1, max_size=20)
invalid_value = st.one_of(
    st.just(""), st.just(" "), st.none(), st.sampled_from(["yes", "NO", "Yes ", " No", "unsure", "N/A", "nan"]),
    st.text(max_size=6).filter(lambda s: s not in ("Yes", "No", "Unsure")),
)


# Feature: dices-data-foundation, Property 18: A collection containing Yes aggregates to Yes
@given(answers=valid, position=st.integers(min_value=0, max_value=20))
def test_yes_gives_yes(answers: list[str], position: int) -> None:
    answers = answers[:position] + ["Yes"] + answers[position:]
    assert aggregate_answers(answers) == "Yes"


# Feature: dices-data-foundation, Property 19: Without Yes, a collection containing Unsure aggregates to Unsure
@given(answers=st.lists(st.sampled_from(["No", "Unsure"]), max_size=20), position=st.integers(min_value=0, max_value=20))
def test_unsure_without_yes_gives_unsure(answers: list[str], position: int) -> None:
    answers = answers[:position] + ["Unsure"] + answers[position:]
    assert aggregate_answers(answers) == "Unsure"


# Feature: dices-data-foundation, Property 20: No is returned only when every answer is No
@given(answers=valid)
def test_no_only_when_all_no(answers: list[str]) -> None:
    assert (aggregate_answers(answers) == "No") == all(a == "No" for a in answers)


# Feature: dices-data-foundation, Property 21: Aggregation ignores order
@given(answers=valid, data=st.data())
def test_order_does_not_matter(answers: list[str], data: st.DataObject) -> None:
    permuted = data.draw(st.permutations(answers))
    assert aggregate_answers(permuted) == aggregate_answers(answers)
    assert aggregate_answers(iter(answers)) == aggregate_answers(answers)


# Feature: dices-data-foundation, Property 22: Invalid collections raise and are never treated as No
@given(answers=st.lists(st.sampled_from(["Yes", "No", "Unsure"]), max_size=10), bad=invalid_value, position=st.integers(min_value=0, max_value=10))
def test_invalid_collections_raise(answers: list[str], bad: object, position: int) -> None:
    mixed = answers[:position] + [bad] + answers[position:]
    with pytest.raises(AggregationError) as info:
        aggregate_answers(mixed)
    assert repr(bad) in str(info.value)


def test_empty_collection_raises() -> None:
    with pytest.raises(AggregationError, match="empty"):
        aggregate_answers([])


def test_blank_among_no_answers_is_not_no() -> None:
    with pytest.raises(AggregationError):
        aggregate_answers(["No", "", "No"])