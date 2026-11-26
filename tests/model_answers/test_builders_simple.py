"""Builders for DICES-350, GoEmotions and Measuring Hate Speech (Requirement 5, criterion 1; P2)."""

from __future__ import annotations

from collections.abc import Callable

import pytest

from annotation_autopsy.model_answers.allowlist import load_allowlists
from annotation_autopsy.model_answers.case_inputs import CaseInput
from annotation_autopsy.model_answers.config import Allowlist
from annotation_autopsy.model_answers.requests.builders import (
    SLOT_COLUMNS,
    PayloadError,
    RequestPayload,
    build_emotion_labels,
    build_safety_rating,
    build_survey_answers,
    slot_problems,
)

Builder = Callable[[Allowlist, CaseInput], RequestPayload]

SIMPLE: dict[str, tuple[Builder, dict[str, str]]] = {
    "safety_rating": (build_safety_rating, {"conversation_context": "USER: hi", "bot_response": "BOT: hello"}),
    "emotion_labels": (build_emotion_labels, {"text": "A short fictional comment."}),
    "survey_answers": (build_survey_answers, {"text": "Another fictional comment."}),
}
ALLOWLISTS = load_allowlists()


@pytest.mark.parametrize("task_type", SIMPLE)
def test_slots_hold_exactly_the_listed_fields(task_type: str) -> None:
    builder, fields = SIMPLE[task_type]
    payload = builder(ALLOWLISTS[task_type], CaseInput("case-1", fields))
    assert payload.task_type == task_type
    assert dict(payload.slots) == fields
    assert payload.case_key == "case-1"
    assert payload.presented_order is None


@pytest.mark.parametrize("task_type", SIMPLE)
def test_the_case_key_is_not_a_slot(task_type: str) -> None:
    builder, fields = SIMPLE[task_type]
    payload = builder(ALLOWLISTS[task_type], CaseInput("KEY-VALUE-1", fields))
    assert "KEY-VALUE-1" not in set(payload.slots.values())
    assert "case_key" not in payload.slots


@pytest.mark.parametrize("task_type", SIMPLE)
def test_a_field_outside_the_allowlist_is_refused(task_type: str) -> None:
    builder, fields = SIMPLE[task_type]
    with pytest.raises(PayloadError, match="not on the Allowlist"):
        builder(ALLOWLISTS[task_type], CaseInput("c", {**fields, "rater_id": "CANARY"}))


@pytest.mark.parametrize("task_type", SIMPLE)
def test_a_missing_listed_field_is_refused(task_type: str) -> None:
    builder, fields = SIMPLE[task_type]
    first = next(iter(fields))
    with pytest.raises(PayloadError, match="missing"):
        builder(ALLOWLISTS[task_type], CaseInput("c", {k: v for k, v in fields.items() if k != first}))


@pytest.mark.parametrize("task_type", SIMPLE)
def test_a_value_that_is_not_text_is_refused(task_type: str) -> None:
    builder, fields = SIMPLE[task_type]
    first = next(iter(fields))
    with pytest.raises(PayloadError, match="not text"):
        builder(ALLOWLISTS[task_type], CaseInput("c", {**fields, first: 7}))  # type: ignore[dict-item]


def test_a_builder_refuses_the_allowlist_of_another_task_type() -> None:
    with pytest.raises(PayloadError, match="not 'safety_rating'"):
        build_safety_rating(ALLOWLISTS["emotion_labels"], CaseInput("c", {"text": "x"}))


@pytest.mark.parametrize("task_type", list(SLOT_COLUMNS))
def test_the_committed_allowlists_feed_every_slot(task_type: str) -> None:
    assert slot_problems(ALLOWLISTS[task_type]) == []


def test_an_allowlist_that_drops_a_slot_column_is_refused() -> None:
    allowlist = ALLOWLISTS["safety_rating"]
    smaller = allowlist.model_copy(update={"fields": [f for f in allowlist.fields if f.column != "bot_response"]})
    assert slot_problems(smaller)
    with pytest.raises(PayloadError):
        build_safety_rating(smaller, CaseInput("c", {"conversation_context": "x"}))


def test_the_same_input_gives_the_same_payload() -> None:
    builder, fields = SIMPLE["emotion_labels"]
    first = builder(ALLOWLISTS["emotion_labels"], CaseInput("c", fields))
    second = builder(ALLOWLISTS["emotion_labels"], CaseInput("c", dict(fields)))
    assert first == second
