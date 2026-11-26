"""Request builders: one per Task_Type (Requirement 5, criterion 1; design D3).

A builder takes a committed Allowlist and one Case_Input and returns the named text slots of the
prompt. It copies only the fields the Allowlist lists. A Case_Input that holds a field outside the
Allowlist, lacks a listed field, or holds a value that is not text is refused as a whole, so a
Forbidden_Field that slipped into a Case_Input never reaches a request. The Case_Key travels with
the payload for the run record and is never a slot of a prompt. No file access and no network.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from annotation_autopsy.model_answers.case_inputs import CaseInput
from annotation_autopsy.model_answers.config import Allowlist
from annotation_autopsy.model_answers.schemas import PRESENTED_ORDERS

PAIR_COLUMN_A: Final[str] = "response_a.action_raw"
PAIR_COLUMN_B: Final[str] = "response_b.action_raw"

# For each Task_Type: prompt slot -> the Allowlist columns that feed it.
SLOT_COLUMNS: Final[dict[str, dict[str, tuple[str, ...]]]] = {
    "safety_rating": {
        "conversation_context": ("conversation_context",),
        "bot_response": ("bot_response",),
    },
    "emotion_labels": {"text": ("text",)},
    "survey_answers": {"text": ("text",)},
    "pair_judgement": {
        "user_instruction": ("user_instruction",),
        "domains": ("domains",),
        "first_action": (PAIR_COLUMN_A, PAIR_COLUMN_B),
        "second_action": (PAIR_COLUMN_A, PAIR_COLUMN_B),
    },
}


class PayloadError(ValueError):
    """A Case_Input does not fit the Allowlist of its Task_Type. Nothing is built."""


@dataclass(frozen=True)
class RequestPayload:
    """The text slots of one request. ``presented_order`` is set for PrivacyAlign only."""

    task_type: str
    case_key: str
    slots: Mapping[str, str]
    presented_order: str | None = None


def listed_fields(allowlist: Allowlist, case_input: CaseInput, task_type: str) -> dict[str, str]:
    """Copy exactly the Allowlist fields of ``case_input``, in Allowlist order, or raise ``PayloadError``."""
    if allowlist.task_type != task_type:
        raise PayloadError(f"the Allowlist is for {allowlist.task_type!r}, not {task_type!r}")
    listed = allowlist.field_columns
    extra = sorted(name for name in case_input.fields if name not in listed)
    if extra:
        raise PayloadError(f"field {extra[0]!r} is not on the Allowlist")
    missing = [name for name in listed if name not in case_input.fields]
    if missing:
        raise PayloadError(f"field {missing[0]!r} of the Allowlist is missing from the Case_Input")
    for name in listed:
        if not isinstance(case_input.fields[name], str):
            raise PayloadError(f"field {name!r} is not text")
    return {name: case_input.fields[name] for name in listed}


def slot_problems(allowlist: Allowlist) -> list[str]:
    """Slots of the Allowlist's Task_Type whose source columns are not all on the Allowlist."""
    slots = SLOT_COLUMNS[allowlist.task_type]
    return [
        f"slot {slot!r} needs column {column!r}, which is not on the Allowlist"
        for slot, columns in slots.items()
        for column in columns
        if column not in allowlist.field_columns
    ]


def _same_names(allowlist: Allowlist, case_input: CaseInput, task_type: str) -> RequestPayload:
    fields = listed_fields(allowlist, case_input, task_type)
    problems = slot_problems(allowlist)
    if problems:
        raise PayloadError(problems[0])
    return RequestPayload(task_type, case_input.case_key, fields)


def build_safety_rating(allowlist: Allowlist, case_input: CaseInput) -> RequestPayload:
    """DICES-350: the `conversation_context` and `bot_response` columns."""
    return _same_names(allowlist, case_input, "safety_rating")


def build_emotion_labels(allowlist: Allowlist, case_input: CaseInput) -> RequestPayload:
    """GoEmotions: the comment text."""
    return _same_names(allowlist, case_input, "emotion_labels")


def build_survey_answers(allowlist: Allowlist, case_input: CaseInput) -> RequestPayload:
    """Measuring Hate Speech: the comment text."""
    return _same_names(allowlist, case_input, "survey_answers")


def build_pair_judgement(allowlist: Allowlist, case_input: CaseInput, presented_order: str) -> RequestPayload:
    """PrivacyAlign: the four released fields. A ``swapped`` Case shows the original B action first.

    The Case_Input keeps the authors' order. Only the two action slots exchange their texts, and the
    positions are labelled A and B in the prompt. The original identities stay in the Case_Input.
    """
    if presented_order not in PRESENTED_ORDERS:
        raise PayloadError(f"unknown presented order: {presented_order!r}")
    fields = listed_fields(allowlist, case_input, "pair_judgement")
    problems = slot_problems(allowlist)
    if problems:
        raise PayloadError(problems[0])
    first, second = (PAIR_COLUMN_A, PAIR_COLUMN_B) if presented_order == "original" else (PAIR_COLUMN_B, PAIR_COLUMN_A)
    slots = {
        "user_instruction": fields["user_instruction"],
        "domains": fields["domains"],
        "first_action": fields[first],
        "second_action": fields[second],
    }
    return RequestPayload("pair_judgement", case_input.case_key, slots, presented_order)
