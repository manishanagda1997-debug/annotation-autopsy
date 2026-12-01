"""Properties 22 to 24 and the gold key schema (dev-benchmark-tools tasks 9.3 to 9.5; Req 14, 15.1, 16.6, 21.3)."""
from __future__ import annotations

import json
import pprint
import random
import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.case.hidden_names import HIDDEN_FIELD_NAMES
from annotation_autopsy.benchmark.case.ids import SPLIT_NAMES, case_id_for, pseudonym_for
from annotation_autopsy.benchmark.case.schema import CASE_INPUT_FIELDS, DISPUTABLE_FIELDS, CaseInput
from annotation_autopsy.benchmark.case.writer import case_input_bytes
from annotation_autopsy.benchmark.gold.schema import GoldJudgements, GoldKey
from tests.support.benchmark_cases import RATING_FIELDS, make_case, make_gold
from tests.support.benchmark_fixture import GOLD_MARKER

# ---------------------------------------------------------------- Property 22: serialisation


@given(n=st.integers(1, 10), seed=st.integers(0, 10**6), shuffle=st.randoms())
def test_write_read_write_gives_equal_objects_and_bytes(n: int, seed: int, shuffle: random.Random) -> None:
    cases = [make_case(i, seed=seed) for i in range(n)]
    first = case_input_bytes(cases)
    reordered = list(cases)
    shuffle.shuffle(reordered)
    assert case_input_bytes(reordered) == first
    read = [CaseInput.model_validate(c) for c in json.loads(first)["cases"]]
    assert read == sorted(cases, key=lambda c: c.case_id) and case_input_bytes(read) == first
    assert [c.case_id for c in read] == sorted(c.case_id for c in read)


def test_a_repeated_case_id_cannot_be_written() -> None:
    case = make_case(0)
    with pytest.raises(ValueError):
        case_input_bytes([case, case])


# ---------------------------------------------------------------- Property 23: shape


@given(index=st.integers(0, 500), answer=st.sampled_from(["Yes", "No"]))
def test_built_case_shape(index: int, answer: str) -> None:
    case = make_case(index, answer=answer)
    record = case.model_dump()
    assert tuple(record) == CASE_INPUT_FIELDS and len(record) == 10
    assert record["qc_decision"] == "reject" and record["guideline_version"] == "1.0"
    assert record["recorded_answer"] == record["annotation"][record["disputed_field"]] == answer
    assert record["disputed_field"] in DISPUTABLE_FIELDS
    assert set(record["annotation"]) == set(RATING_FIELDS)


# ---------------------------------------------------------------- Property 24: identifiers


@given(seed=st.integers(0, 10**9), n=st.integers(1, 30))
def test_identifier_properties(seed: int, n: int) -> None:
    conversations = [str(c) for c in range(1, n + 1)]
    raters = [str(800000000 + c) for c in range(n)]
    taken_ids: set[str] = set()
    taken_pseudonyms: set[str] = set()
    for conversation in conversations:
        case_id = case_id_for(seed, conversation, 1, taken_ids, (*conversations, *raters))
        pseudonym = pseudonym_for(seed, conversation, 1, taken_pseudonyms, (*conversations, *raters))
        taken_ids.add(case_id)
        taken_pseudonyms.add(pseudonym)
        assert re.fullmatch(r"[a-z]{12}", case_id) and re.fullmatch(r"[a-z]{10}", pseudonym)
        for forbidden in (*SPLIT_NAMES, *conversations, *raters):
            assert forbidden not in case_id and forbidden not in pseudonym
    assert len(taken_ids) == len(taken_pseudonyms) == n


def test_the_same_seed_gives_the_same_identifiers_and_a_new_revision_a_new_one() -> None:
    assert case_id_for(5, "17", 1) == case_id_for(5, "17", 1)
    assert case_id_for(5, "17", 1) != case_id_for(5, "17", 2)
    assert case_id_for(5, "17", 1) != case_id_for(6, "17", 1)


def test_a_split_name_or_a_taken_value_is_drawn_again() -> None:
    first = case_id_for(3, "9", 1)
    assert case_id_for(3, "9", 1, taken={first}) != first
    blocked = first[2:6]
    assert blocked not in case_id_for(3, "9", 1, forbidden=[blocked])


# ---------------------------------------------------------------- gold schema


def test_gold_key_fields_minus_case_id_are_the_hidden_names() -> None:
    assert tuple(f for f in GoldKey.model_fields if f != "case_id") == HIDDEN_FIELD_NAMES


def test_gold_objects_never_print_their_values() -> None:
    gold = make_gold(make_case(0), 0)
    judgements = GoldJudgements(case_id=gold.case_id, topic_class=GOLD_MARKER, expected_outcome="supported",
                                expected_rules=("2.1",), acceptable_rules=(), rationale=GOLD_MARKER)
    for value in (gold, judgements):
        for form in (repr(value), str(value), format(value), f"{value!r:>30}", pprint.pformat([value, {"k": value}])):
            assert GOLD_MARKER not in form and "supported" not in form and gold.case_id in form
    assert gold.model_dump()["rationale"].startswith("Main explanation:")


def test_gold_key_rejects_unknown_fields_and_values() -> None:
    gold = make_gold(make_case(0), 0).model_dump()
    with pytest.raises(ValueError):
        GoldKey.model_validate({**gold, "extra": 1})
    with pytest.raises(ValueError):
        GoldKey.model_validate({**gold, "expected_outcome": "maybe"})
