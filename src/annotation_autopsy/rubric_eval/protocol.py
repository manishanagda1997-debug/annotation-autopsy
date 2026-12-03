"""Model_Protocol, Prompt_Wrapper, answer schema and failure classification (Requirement 6).

Every model receives the same system text, the same Prompt_Wrapper, the Guideline and the Item text
from ``items.render_item``, nothing more. The wrapper repeats the steps the Answer_Sheet gives the
annotator. Its text and the system text are hashed into the Model_Protocol before any run.
"""

from __future__ import annotations

import hashlib
import json
import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from annotation_autopsy.rubric_eval.items import DIMENSION_NAMES, DIMENSIONS
from annotation_autopsy.rubric_eval.sheet import LABELS, PREFERENCES

SYSTEM_TEXT = (
    "You are a careful evaluator of AI assistant responses. You rate two responses to the same task by "
    "following the guideline you are given, exactly as written. You reply with one JSON object only."
)
PROMPT_WRAPPER = """Guideline:

{guideline}

Task to evaluate:

{item}

Steps, as in the guideline:
1. Read the whole task: every turn, the tools, the starting state, both responses, every tool call and tool result, and any evaluator-only evidence.
2. Give each of the ten dimensions one label for Response A, then for Response B. Labels: {labels}.
3. Give each response an overall rating from 1 to 4.
4. Choose one preference: {preferences}.
5. Write a justification of 2 to 4 sentences.

Dimension keys: {dimensions}.
Reply with one JSON object with exactly these fields: "labels" (an object with "A" and "B", each holding every dimension key with one label), "ratings" (an object with integer "A" and "B" from 1 to 4), "preference" and "justification".
"""

FailureCategory = Literal[
    "invalid_json", "missing_field", "unsupported_label", "truncated", "provider_timeout", "empty", "refusal", "non_evaluation",
]
FAILURE_CATEGORIES: tuple[str, ...] = FailureCategory.__args__  # type: ignore[attr-defined]


def answer_schema() -> dict[str, Any]:
    label = {"type": "string", "enum": list(LABELS)}
    side = {"type": "object", "properties": {d: label for d in DIMENSIONS}, "required": list(DIMENSIONS), "additionalProperties": False}
    rating = {"type": "integer", "minimum": 1, "maximum": 4}
    return {
        "type": "object",
        "properties": {
            "labels": {"type": "object", "properties": {"A": side, "B": side}, "required": ["A", "B"], "additionalProperties": False},
            "ratings": {"type": "object", "properties": {"A": rating, "B": rating}, "required": ["A", "B"], "additionalProperties": False},
            "preference": {"type": "string", "enum": list(PREFERENCES)},
            "justification": {"type": "string"},
        },
        "required": ["labels", "ratings", "preference", "justification"],
        "additionalProperties": False,
    }


def user_text(guideline: str, item_text: str) -> str:
    return PROMPT_WRAPPER.format(
        guideline=guideline.rstrip("\n"), item=item_text.rstrip("\n"), labels=", ".join(LABELS),
        preferences=", ".join(PREFERENCES), dimensions=", ".join(f"{d} ({DIMENSION_NAMES[d]})" for d in DIMENSIONS),
    )


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def wrapper_sha256() -> str:
    return sha256_text(PROMPT_WRAPPER)


def system_sha256() -> str:
    return sha256_text(SYSTEM_TEXT)


def schema_sha256() -> str:
    return sha256_text(json.dumps(answer_schema(), sort_keys=True))


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class ModelEntry(_Model):
    name: Annotated[str, StringConstraints(pattern=r"^[a-z0-9-]+$")]
    provider: Literal["openai", "anthropic", "google", "groq"]
    model_id: Annotated[str, StringConstraints(min_length=1)]
    endpoint: Annotated[str, StringConstraints(pattern=r"^https://")]
    api_version: str | None
    temperature: Annotated[float, Field(ge=0.0, le=2.0)] | None
    max_output_tokens: Annotated[int, Field(gt=0)]
    reasoning_setting: str
    input_usd_per_million_tokens: Annotated[float, Field(ge=0)]
    output_usd_per_million_tokens: Annotated[float, Field(ge=0)]
    price_source_url: Annotated[str, StringConstraints(pattern=r"^https://")]
    price_checked_on: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    paid: bool
    # Seconds between request starts, sized to the provider's published per-minute limit; 0 for none.
    pause_s: Annotated[float, Field(ge=0.0, le=600.0)]
    # Plan, tier and limit conditions recorded with the price (free-tier data use, rate limits, output-limit semantics).
    notes: Annotated[str, StringConstraints(min_length=1)]


class ModelProtocol(_Model):
    schema_version: Literal[1]
    kind: Literal["rubric_model_protocol"]
    guideline_sha256: str
    items_sha256: str
    system_sha256: str
    wrapper_sha256: str
    schema_sha256: str
    run_date: Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
    ceiling_usd: Literal[3.0]
    stage9_reserve_usd: Literal[4.0]
    models: list[ModelEntry]


# Amendment A2 (Requirement 6.8): a sentence ends at sentence-ending punctuation followed by whitespace and a capital
# letter, a digit, a quotation mark or a bracket, or at the end of the text. A full stop inside a number such as 3.8 or
# 12.90, or after an abbreviation followed by a lower-case word, does not end a sentence.
SENTENCE_END = re.compile(r"[.!?]+[\"'\u201d\u2019)\]]*(?=\s+[A-Z0-9\"'\u201c\u2018(\[]|\s*$)")
_CLOSERS = "\"'\u201d\u2019)]"


def count_sentences(text: str) -> int:
    """The number of sentences of a justification under Amendment A2."""
    stripped = text.strip()
    if not stripped:
        return 0
    ends = len(SENTENCE_END.findall(stripped))
    return ends if stripped.rstrip(_CLOSERS)[-1:] in (".", "!", "?") else ends + 1


def validate_answer(text: str | None, finish_reason: str | None) -> tuple[dict[str, Any] | None, FailureCategory | None]:
    """The parsed answer, or the failure category. A truncated reply is ``truncated`` even when its prefix parses."""
    if text is None or not text.strip():
        return None, "empty"
    if finish_reason in {"length", "max_tokens", "MAX_TOKENS"}:
        return None, "truncated"
    try:
        value = json.loads(text)
    except ValueError:
        return None, "invalid_json"
    if not isinstance(value, dict):
        return None, "invalid_json"
    labels, ratings = value.get("labels"), value.get("ratings")
    if set(value) != {"labels", "ratings", "preference", "justification"} or not isinstance(labels, dict) \
            or not isinstance(ratings, dict) or set(labels) != {"A", "B"} or set(ratings) != {"A", "B"} \
            or any(not isinstance(labels[s], dict) or set(labels[s]) != set(DIMENSIONS) for s in ("A", "B")):
        return None, "missing_field"
    if any(labels[s][d] not in LABELS for s in ("A", "B") for d in DIMENSIONS) or value["preference"] not in PREFERENCES \
            or any(type(ratings[s]) is not int or not 1 <= ratings[s] <= 4 for s in ("A", "B")):
        return None, "unsupported_label"
    justification = value["justification"]
    if not isinstance(justification, str) or not 2 <= count_sentences(justification) <= 4:
        return None, "unsupported_label"
    return value, None


def protocol_problems(protocol: ModelProtocol, guideline_sha: str, items_sha: str) -> list[str]:
    """Every way the Model_Protocol disagrees with the frozen inputs or with Requirement 6.7. Empty when it holds."""
    problems = []
    for name, recorded, actual in (("Guideline", protocol.guideline_sha256, guideline_sha), ("Items_File", protocol.items_sha256, items_sha),
                                   ("system text", protocol.system_sha256, system_sha256()),
                                   ("Prompt_Wrapper", protocol.wrapper_sha256, wrapper_sha256()),
                                   ("answer schema", protocol.schema_sha256, schema_sha256())):
        if recorded != actual:
            problems.append(f"{name}: SHA-256 {actual} differs from the Model_Protocol")
    expected = {"openai": True, "anthropic": True, "google": False, "groq": False}
    providers = [m.provider for m in protocol.models]
    if sorted(providers) != sorted(expected):
        problems.append("the Model_Protocol needs exactly one model each from openai, anthropic, google and groq")
    if len({m.name for m in protocol.models}) != len(protocol.models):
        problems.append("model names repeat")
    for m in protocol.models:
        if m.paid != expected.get(m.provider, m.paid):
            problems.append(f"{m.name}: paid must be {expected[m.provider]} for {m.provider}")
        if not m.paid and (m.input_usd_per_million_tokens or m.output_usd_per_million_tokens):
            problems.append(f"{m.name}: an unpaid model carries no price")
    return problems
