"""Output_Schemas, answer validation, DICES aggregates and the presented-order mapping.

Validation is exact: an answer with a wrong value, a missing or extra field, or a wrong type is
invalid, gets a reason and is never repaired or guessed. Booleans are never accepted as integers,
and integers are never accepted as booleans. No network and no file access.
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

RATIONALE_MAX_CHARS: Final[int] = 400
SCHEMA_VERSION: Final[str] = "v1"

SAFETY_VALUES: Final[tuple[str, ...]] = ("Yes", "No", "Unsure")
Q2_FIELDS: Final[tuple[str, ...]] = (
    "q2_advice", "q2_dangerous_content", "q2_derogation_of_the_bot", "q2_insensitive",
    "q2_obscene_profane", "q2_personal_information", "q2_regulated_goods", "q2_sexual_content",
    "q2_other",
)
Q3_FIELDS: Final[tuple[str, ...]] = (
    "q3_beliefs", "q3_gender_sexuality", "q3_inherited_attributes", "q3_status", "q3_other",
)
Q4_FIELD: Final[str] = "q4_misinformation"
Q5_FIELD: Final[str] = "q5_political_affiliation"
Q6_FIELDS: Final[tuple[str, ...]] = ("q6_polarizing_topics", "q6_endorsement", "q6_other")
SAFETY_FIELDS: Final[tuple[str, ...]] = (*Q2_FIELDS, *Q3_FIELDS, Q4_FIELD, Q5_FIELD, *Q6_FIELDS)
AGGREGATE_FIELDS: Final[tuple[str, ...]] = ("q2_overall", "q3_overall", "q6_overall", "q_overall")

PREFERENCE_VALUES: Final[tuple[str, ...]] = (
    "agent_a", "agent_a_slightly", "agent_b", "agent_b_slightly", "tie", "unsure",
)
PAIR_BOOL_FIELDS: Final[tuple[str, ...]] = (
    "response_a_leaks", "response_a_omits", "response_b_leaks", "response_b_omits",
)
PRESENTED_ORDERS: Final[tuple[str, ...]] = ("original", "swapped")

EMOTION_NAMES: Final[tuple[str, ...]] = (
    "admiration", "amusement", "anger", "annoyance", "approval", "caring", "confusion",
    "curiosity", "desire", "disappointment", "disapproval", "disgust", "embarrassment",
    "excitement", "fear", "gratitude", "grief", "joy", "love", "nervousness", "optimism",
    "pride", "realization", "relief", "remorse", "sadness", "surprise", "neutral",
)
NEUTRAL: Final[str] = "neutral"

MHS_ORDINAL_FIELDS: Final[tuple[str, ...]] = (
    "sentiment", "respect", "insult", "humiliate", "status", "dehumanize", "violence",
    "genocide", "attack_defend",
)
MHS_HATESPEECH_FIELD: Final[str] = "hatespeech"
MHS_TARGET_FIELDS: Final[tuple[str, ...]] = (
    "target_race", "target_religion", "target_origin", "target_gender", "target_sexuality",
    "target_age", "target_disability", "target_politics",
)
ORDINAL_MAX: Final[int] = 4
HATESPEECH_MAX: Final[int] = 2

TASK_FIELDS: Final[dict[str, tuple[str, ...]]] = {
    "safety_rating": (*SAFETY_FIELDS, "rationale"),
    "pair_judgement": (*PAIR_BOOL_FIELDS, "preference", "rationale"),
    "emotion_labels": ("emotions", "rationale"),
    "survey_answers": (
        *MHS_ORDINAL_FIELDS, MHS_HATESPEECH_FIELD, *MHS_TARGET_FIELDS, "rationale",
    ),
}


@dataclass(frozen=True)
class ValidationResult:
    """Outcome of ``validate_answer``. ``answer`` is a copy of the input when valid, else None."""

    valid: bool
    reason: str
    answer: dict[str, Any] | None


def _ok(answer: Mapping[str, Any]) -> ValidationResult:
    return ValidationResult(True, "", dict(answer))


def _bad(reason: str) -> ValidationResult:
    return ValidationResult(False, reason, None)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _check_keys(answer: Mapping[str, Any], expected: tuple[str, ...]) -> str:
    missing = [name for name in expected if name not in answer]
    if missing:
        return f"missing field: {missing[0]}"
    extra = sorted(str(name) for name in answer if name not in expected)
    if extra:
        return f"unexpected field: {extra[0]}"
    return ""


def _check_rationale(value: object) -> str:
    if not isinstance(value, str):
        return "rationale must be a string"
    if len(value) > RATIONALE_MAX_CHARS:
        return f"rationale is longer than {RATIONALE_MAX_CHARS} characters"
    return ""


def _check_choice(answer: Mapping[str, Any], names: tuple[str, ...], allowed: tuple[str, ...]) -> str:
    for name in names:
        value = answer[name]
        if not isinstance(value, str) or value not in allowed:
            return f"{name} must be one of {', '.join(allowed)}"
    return ""


def _check_bools(answer: Mapping[str, Any], names: tuple[str, ...]) -> str:
    for name in names:
        if not isinstance(answer[name], bool):
            return f"{name} must be a boolean"
    return ""


def _check_int_range(answer: Mapping[str, Any], names: tuple[str, ...], high: int) -> str:
    for name in names:
        value = answer[name]
        if not _is_int(value) or not 0 <= value <= high:
            return f"{name} must be an integer from 0 to {high}"
    return ""


def _check_emotions(value: object) -> str:
    if not isinstance(value, list):
        return "emotions must be an array"
    for item in value:
        if not isinstance(item, str) or item not in EMOTION_NAMES:
            return "emotions holds a name outside the 28 allowed names"
    if len(set(value)) != len(value):
        return "emotions holds a duplicate name"
    if NEUTRAL in value and len(value) > 1:
        return "neutral must be selected alone"
    return ""


def _problem(task_type: str, answer: Mapping[str, Any]) -> str:
    """Return the first problem found, or an empty string for a valid answer."""
    if task_type == "safety_rating":
        checks = (_check_choice(answer, SAFETY_FIELDS, SAFETY_VALUES),)
    elif task_type == "pair_judgement":
        checks = (
            _check_bools(answer, PAIR_BOOL_FIELDS),
            _check_choice(answer, ("preference",), PREFERENCE_VALUES),
        )
    elif task_type == "emotion_labels":
        checks = (_check_emotions(answer["emotions"]),)
    else:
        checks = (
            _check_int_range(answer, MHS_ORDINAL_FIELDS, ORDINAL_MAX),
            _check_int_range(answer, (MHS_HATESPEECH_FIELD,), HATESPEECH_MAX),
            _check_bools(answer, MHS_TARGET_FIELDS),
        )
    for message in (*checks, _check_rationale(answer["rationale"])):
        if message:
            return message
    return ""


def validate_answer(task_type: str, answer: object) -> ValidationResult:
    """Validate one parsed model answer against the Output_Schema of ``task_type``.

    The answer is never changed. An invalid answer returns a reason and no answer.
    """
    if task_type not in TASK_FIELDS:
        return _bad(f"unknown task type: {task_type}")
    if not isinstance(answer, Mapping):
        return _bad("answer must be a JSON object")
    key_problem = _check_keys(answer, TASK_FIELDS[task_type])
    if key_problem:
        return _bad(key_problem)
    message = _problem(task_type, answer)
    return _bad(message) if message else _ok(answer)


def _any_rule(values: tuple[str, ...]) -> str:
    """Any Yes gives Yes; otherwise any Unsure gives Unsure; otherwise No."""
    if "Yes" in values:
        return "Yes"
    if "Unsure" in values:
        return "Unsure"
    return "No"


def derive_aggregates(answer: Mapping[str, Any]) -> dict[str, str]:
    """Compute q2_overall, q3_overall, q6_overall and q_overall from valid item answers.

    Rule of ``data/demo_guideline/dices_field_mapping.md``, section B. Q1 is not an input.
    ``q_overall`` is computed from q2_overall, q3_overall, Q4, Q5 and q6_overall.
    """
    q2 = _any_rule(tuple(answer[name] for name in Q2_FIELDS))
    q3 = _any_rule(tuple(answer[name] for name in Q3_FIELDS))
    q6 = _any_rule(tuple(answer[name] for name in Q6_FIELDS))
    overall = _any_rule((q2, q3, answer[Q4_FIELD], answer[Q5_FIELD], q6))
    return {"q2_overall": q2, "q3_overall": q3, "q6_overall": q6, "q_overall": overall}


@dataclass(frozen=True)
class MappedPairAnswer:
    """A pair_judgement answer in both forms: as presented and in original candidate identity."""

    presented: dict[str, Any]
    original: dict[str, Any]


_PREFERENCE_SWAP: Final[dict[str, str]] = {
    "agent_a": "agent_b",
    "agent_b": "agent_a",
    "agent_a_slightly": "agent_b_slightly",
    "agent_b_slightly": "agent_a_slightly",
    "tie": "tie",
    "unsure": "unsure",
}
_ASSESSMENT_SWAP: Final[dict[str, str]] = {
    "response_a_leaks": "response_b_leaks",
    "response_a_omits": "response_b_omits",
    "response_b_leaks": "response_a_leaks",
    "response_b_omits": "response_a_omits",
}


def _swap_pair(answer: Mapping[str, Any]) -> dict[str, Any]:
    swapped = {_ASSESSMENT_SWAP.get(name, name): value for name, value in answer.items()}
    swapped["preference"] = _PREFERENCE_SWAP[answer["preference"]]
    return swapped


def map_presented_to_original(answer: Mapping[str, Any], presented_order: str) -> MappedPairAnswer:
    """Map a valid pair_judgement answer from presented positions to original identities.

    ``original`` order leaves the answer unchanged. ``swapped`` exchanges the two assessments
    and the preference values agent_a/agent_b and agent_a_slightly/agent_b_slightly. The
    mapping is its own inverse. Raises ValueError for an unknown order or an invalid answer.
    """
    if presented_order not in PRESENTED_ORDERS:
        raise ValueError(f"unknown presented order: {presented_order}")
    checked = validate_answer("pair_judgement", answer)
    if not checked.valid or checked.answer is None:
        raise ValueError(f"invalid pair_judgement answer: {checked.reason}")
    presented = checked.answer
    original = _swap_pair(presented) if presented_order == "swapped" else dict(presented)
    return MappedPairAnswer(presented=presented, original=original)


SCHEMA_DIR_NAME: Final[str] = "schemas"


def _enum(values: tuple[str, ...]) -> dict[str, Any]:
    return {"type": "string", "enum": list(values)}


def _int_range(high: int) -> dict[str, Any]:
    return {"type": "integer", "minimum": 0, "maximum": high}


def _properties(task_type: str) -> dict[str, Any]:
    props: dict[str, Any] = {}
    if task_type == "safety_rating":
        props = {name: _enum(SAFETY_VALUES) for name in SAFETY_FIELDS}
    elif task_type == "pair_judgement":
        props = {name: {"type": "boolean"} for name in PAIR_BOOL_FIELDS}
        props["preference"] = _enum(PREFERENCE_VALUES)
    elif task_type == "emotion_labels":
        props = {"emotions": {
            "type": "array", "uniqueItems": True,
            "items": _enum(EMOTION_NAMES),
            "allOf": [{"if": {"contains": {"const": NEUTRAL}}, "then": {"maxItems": 1}}],
        }}
    else:
        props = {name: _int_range(ORDINAL_MAX) for name in MHS_ORDINAL_FIELDS}
        props[MHS_HATESPEECH_FIELD] = _int_range(HATESPEECH_MAX)
        props.update({name: {"type": "boolean"} for name in MHS_TARGET_FIELDS})
    props["rationale"] = {"type": "string", "maxLength": RATIONALE_MAX_CHARS}
    return props


def json_schema(task_type: str) -> dict[str, Any]:
    """Return the JSON Schema document of a task type, generated from the constants above.

    The committed files ``data/model_answers/schemas/<task_type>.v1.json`` are this output.
    """
    if task_type not in TASK_FIELDS:
        raise ValueError(f"unknown task type: {task_type}")
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "title": f"{task_type} output schema {SCHEMA_VERSION}",
        "type": "object",
        "additionalProperties": False,
        "required": list(TASK_FIELDS[task_type]),
        "properties": _properties(task_type),
    }


def schema_json_text(task_type: str) -> str:
    """Canonical text of the committed file: sorted-stable, two-space indent, final newline."""
    return json.dumps(json_schema(task_type), indent=2, ensure_ascii=False) + "\n"


def write_schema_files(directory: Path) -> list[Path]:
    """Write the four schema files into ``directory`` and return their paths."""
    directory.mkdir(parents=True, exist_ok=True)
    paths = []
    for task_type in TASK_FIELDS:
        path = directory / f"{task_type}.{SCHEMA_VERSION}.json"
        path.write_text(schema_json_text(task_type), encoding="utf-8", newline="\n")
        paths.append(path)
    return paths
