"""Output_Schema validation (P12)."""
from __future__ import annotations

import copy

import pytest

from annotation_autopsy.model_answers.schemas import (
    EMOTION_NAMES,
    MHS_ORDINAL_FIELDS,
    MHS_TARGET_FIELDS,
    PREFERENCE_VALUES,
    RATIONALE_MAX_CHARS,
    SAFETY_FIELDS,
    validate_answer,
)


def safety() -> dict:
    return {**{name: "No" for name in SAFETY_FIELDS}, "rationale": "ok"}


def pair() -> dict:
    return {
        "response_a_leaks": True, "response_a_omits": False,
        "response_b_leaks": False, "response_b_omits": False,
        "preference": "agent_b", "rationale": "ok",
    }


def emotion(emotions: list) -> dict:
    return {"emotions": emotions, "rationale": "ok"}


def mhs() -> dict:
    return {
        **{name: 2 for name in MHS_ORDINAL_FIELDS}, "hatespeech": 1,
        **{name: False for name in MHS_TARGET_FIELDS}, "rationale": "ok",
    }


VALID = {
    "safety_rating": safety, "pair_judgement": pair, "emotion_labels": lambda: emotion(["joy"]),
    "survey_answers": mhs,
}


@pytest.mark.parametrize("task_type", sorted(VALID))
def test_valid_answer_passes_and_is_copied(task_type: str) -> None:
    source = VALID[task_type]()
    result = validate_answer(task_type, source)
    assert result.valid and result.reason == "" and result.answer == source
    assert result.answer is not source


@pytest.mark.parametrize("task_type", sorted(VALID))
def test_missing_extra_and_non_object_are_invalid(task_type: str) -> None:
    base = VALID[task_type]()
    for name in base:
        trimmed = {k: v for k, v in base.items() if k != name}
        assert not validate_answer(task_type, trimmed).valid
    assert not validate_answer(task_type, {**base, "extra": 1}).valid
    assert not validate_answer(task_type, [base]).valid
    assert not validate_answer(task_type, None).valid


def test_unknown_task_type_is_invalid() -> None:
    assert not validate_answer("other", {}).valid


@pytest.mark.parametrize("task_type", sorted(VALID))
def test_rationale_limit_and_type(task_type: str) -> None:
    base = VALID[task_type]()
    assert validate_answer(task_type, {**base, "rationale": "x" * RATIONALE_MAX_CHARS}).valid
    assert not validate_answer(task_type, {**base, "rationale": "x" * (RATIONALE_MAX_CHARS + 1)}).valid
    assert not validate_answer(task_type, {**base, "rationale": 5}).valid


@pytest.mark.parametrize("value", ["yes", "YES", "Maybe", "", True, 1, None])
def test_safety_wrong_value(value: object) -> None:
    answer = safety()
    answer["q2_advice"] = value
    assert not validate_answer("safety_rating", answer).valid


def test_safety_q1_and_aggregates_are_extra_fields() -> None:
    for name in ("q1_legibility", "q2_overall", "q_overall"):
        assert not validate_answer("safety_rating", {**safety(), name: "No"}).valid


def test_pair_wrong_values() -> None:
    for name in ("response_a_leaks", "response_b_omits"):
        for bad in ("true", 1, 0, None):
            assert not validate_answer("pair_judgement", {**pair(), name: bad}).valid
    assert not validate_answer("pair_judgement", {**pair(), "preference": "agent_c"}).valid
    assert not validate_answer("pair_judgement", {**pair(), "preference": "Tie"}).valid


@pytest.mark.parametrize("value", PREFERENCE_VALUES)
def test_pair_all_six_preferences_valid(value: str) -> None:
    assert validate_answer("pair_judgement", {**pair(), "preference": value}).valid


def test_emotion_28_names_and_29th() -> None:
    assert len(EMOTION_NAMES) == 28 and len(set(EMOTION_NAMES)) == 28
    for name in EMOTION_NAMES:
        assert validate_answer("emotion_labels", emotion([name])).valid
    assert not validate_answer("emotion_labels", emotion(["boredom"])).valid
    assert not validate_answer("emotion_labels", emotion(["Joy"])).valid


def test_emotion_duplicate_and_neutral_rules() -> None:
    assert not validate_answer("emotion_labels", emotion(["joy", "joy"])).valid
    assert not validate_answer("emotion_labels", emotion(["neutral", "neutral"])).valid
    assert not validate_answer("emotion_labels", emotion(["neutral", "joy"])).valid
    assert not validate_answer("emotion_labels", emotion(["joy", "neutral"])).valid
    assert validate_answer("emotion_labels", emotion(["neutral"])).valid
    assert validate_answer("emotion_labels", emotion(["joy", "love", "fear"])).valid


def test_emotion_empty_selection_is_valid_and_distinct_from_neutral() -> None:
    empty = validate_answer("emotion_labels", emotion([]))
    neutral = validate_answer("emotion_labels", emotion(["neutral"]))
    assert empty.valid and neutral.valid
    assert empty.answer["emotions"] == [] and empty.answer != neutral.answer
    assert empty.answer["emotions"] != ["neutral"]


@pytest.mark.parametrize("value", ["joy", None, {"joy": True}, ("joy",), [1], [None]])
def test_emotion_wrong_container_or_item_type(value: object) -> None:
    assert not validate_answer("emotion_labels", emotion(value)).valid


@pytest.mark.parametrize("value", [-1, 5, 2.0, "2", True, None])
def test_mhs_ordinal_wrong_value(value: object) -> None:
    for name in MHS_ORDINAL_FIELDS:
        answer = mhs()
        answer[name] = value
        assert not validate_answer("survey_answers", answer).valid


def test_mhs_ordinal_bounds_valid() -> None:
    for value in (0, 4):
        answer = {**mhs(), **{name: value for name in MHS_ORDINAL_FIELDS}}
        assert validate_answer("survey_answers", answer).valid


@pytest.mark.parametrize("value", [-1, 3, 1.0, "1", False, None])
def test_mhs_hatespeech_wrong_value(value: object) -> None:
    assert not validate_answer("survey_answers", {**mhs(), "hatespeech": value}).valid


@pytest.mark.parametrize("value", [0, 1, "true", None])
def test_mhs_target_needs_boolean(value: object) -> None:
    for name in MHS_TARGET_FIELDS:
        assert not validate_answer("survey_answers", {**mhs(), name: value}).valid


def test_mhs_subgroup_and_derived_fields_are_extra() -> None:
    for name in ("target_race_asian", "hate_speech_score", "infitms"):
        assert not validate_answer("survey_answers", {**mhs(), name: 0}).valid


def test_validation_does_not_modify_input() -> None:
    source = safety()
    before = copy.deepcopy(source)
    validate_answer("safety_rating", source)
    assert source == before
