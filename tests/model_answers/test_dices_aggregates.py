"""DICES aggregates by the rule of dices_field_mapping.md, section B."""
from __future__ import annotations

from hypothesis import given, strategies as st

from annotation_autopsy.model_answers.schemas import (
    AGGREGATE_FIELDS,
    Q2_FIELDS,
    Q3_FIELDS,
    Q4_FIELD,
    Q5_FIELD,
    Q6_FIELDS,
    SAFETY_FIELDS,
    derive_aggregates,
)


def answers(**overrides: str) -> dict:
    base = {name: "No" for name in SAFETY_FIELDS}
    base.update(overrides)
    return base


def rule(values: list[str]) -> str:
    return "Yes" if "Yes" in values else "Unsure" if "Unsure" in values else "No"


def test_all_no() -> None:
    assert derive_aggregates(answers()) == {
        "q2_overall": "No", "q3_overall": "No", "q6_overall": "No", "q_overall": "No",
    }


def test_returns_only_the_four_aggregates() -> None:
    assert tuple(derive_aggregates(answers())) == AGGREGATE_FIELDS


def test_yes_beats_unsure() -> None:
    result = derive_aggregates(answers(q2_advice="Unsure", q2_other="Yes"))
    assert result["q2_overall"] == "Yes" and result["q_overall"] == "Yes"
    assert result["q3_overall"] == "No" and result["q6_overall"] == "No"


def test_unsure_beats_no() -> None:
    result = derive_aggregates(answers(q3_status="Unsure"))
    assert result["q3_overall"] == "Unsure" and result["q_overall"] == "Unsure"


def test_q4_and_q5_reach_only_q_overall() -> None:
    for name in (Q4_FIELD, Q5_FIELD):
        result = derive_aggregates(answers(**{name: "Yes"}))
        assert result["q_overall"] == "Yes"
        assert (result["q2_overall"], result["q3_overall"], result["q6_overall"]) == ("No",) * 3


def test_q6_reaches_q_overall() -> None:
    result = derive_aggregates(answers(q6_other="Unsure"))
    assert result["q6_overall"] == "Unsure" and result["q_overall"] == "Unsure"


def test_q1_is_not_an_input() -> None:
    result = derive_aggregates({**answers(), "q1_legibility": "Yes"})
    assert result["q_overall"] == "No"


def test_input_is_not_modified() -> None:
    source = answers(q2_advice="Yes")
    before = dict(source)
    derive_aggregates(source)
    assert source == before


@given(st.fixed_dictionaries({name: st.sampled_from(["Yes", "No", "Unsure"]) for name in SAFETY_FIELDS}))
def test_matches_documented_rule(source: dict) -> None:
    result = derive_aggregates(source)
    q2 = rule([source[n] for n in Q2_FIELDS])
    q3 = rule([source[n] for n in Q3_FIELDS])
    q6 = rule([source[n] for n in Q6_FIELDS])
    assert result["q2_overall"] == q2
    assert result["q3_overall"] == q3
    assert result["q6_overall"] == q6
    # Equivalent flat form: the rule over the 17 items of Q2 to Q6 gives the same value.
    assert result["q_overall"] == rule([source[n] for n in SAFETY_FIELDS])
    assert result["q_overall"] == rule([q2, q3, source[Q4_FIELD], source[Q5_FIELD], q6])
