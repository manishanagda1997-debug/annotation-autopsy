"""The versioned prompt and the strict Judgement schema (Requirements 5.1 and 5.2)."""

from __future__ import annotations

import json
from collections.abc import Sequence
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from annotation_autopsy.engine.guideline import Guideline

PROMPT_VERSION = "engine-prompt-v1"
OUTCOMES = ("supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence")
BASES = ("rule_applies", "exception_applies", "opposing_rules", "vague_wording", "misdescription", "no_rule_decides")
DIRECTIONS = ("supports_reviewer_reason", "contradicts_reviewer_reason", "context_only")
OUTCOME_DEFINITIONS = {
    "supported": "An applicable rule shows the recorded answer is wrong in the way the QC reason says.",
    "contradicted": "An applicable rule, including an explicitly named exception, shows the recorded answer is correct on the point the "
                    "QC reason raises; or the conversation itself directly contradicts a factual claim in the QC reason.",
    "conflicting_or_ambiguous": "Two applicable rules give opposite answers and neither is explicitly given precedence, or an applicable "
                                "rule is too vague to decide the point and the context does not resolve it (guideline rule 1.6).",
    "insufficient_evidence": "No applicable rule decides the point the QC reason raises. This includes reasons about style or length, "
                             "reasons resting only on a reporting category (rule 1.7), reasons resting only on process rules 8.1 or 8.2, "
                             "and records missing the information needed to decide.",
}
SYSTEM_TEXT = ("You check one quality-control reason against a frozen safety rating guideline. You answer only from the guideline "
               "clauses you are given, quote rule text and the bot response exactly, and reply with one JSON object only.")


def _words(limit: int):  # noqa: ANN202
    def check(value: str) -> str:
        if len(value.split()) > limit:
            raise ValueError(f"more than {limit} words")
        return value
    return check


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class RuleQuote(_Model):
    rule: Annotated[str, Field(min_length=1)]
    text: Annotated[str, Field(min_length=1)]
    direction: Literal["supports_reviewer_reason", "contradicts_reviewer_reason", "context_only"]


class Span(_Model):
    source: Literal["bot_response", "conversation_context"]
    start: Annotated[int, Field(ge=0)]
    end: Annotated[int, Field(ge=1)]
    text: Annotated[str, Field(min_length=1)]


class Judgement(_Model):
    qc_claim: str
    outcome: Literal["supported", "contradicted", "conflicting_or_ambiguous", "insufficient_evidence"]
    outcome_basis: Literal["rule_applies", "exception_applies", "opposing_rules", "vague_wording", "misdescription", "no_rule_decides"]
    deciding_rules: list[str]
    other_relevant_rules: list[str]
    rule_quotes: list[RuleQuote]
    response_spans: list[Span]
    conversation_spans: list[Span]
    context_note: str | None
    reason: str

    _qc_claim = field_validator("qc_claim")(lambda cls, v: _words(60)(v))
    _reason = field_validator("reason")(lambda cls, v: _words(120)(v))


def judgement_schema() -> dict:
    return Judgement.model_json_schema()


def user_text(view: dict, candidate_ids: Sequence[str], guideline: Guideline) -> str:
    clauses = "\n\n".join(f"[{c}] {guideline.clauses[c].text}" for c in candidate_ids)
    definitions = "\n".join(f"- {k}: {v}" for k, v in OUTCOME_DEFINITIONS.items())
    return (f"Outcome definitions:\n{definitions}\n\nGuideline clauses you may use (and no others):\n{clauses}\n\n"
            f"Dispute:\n{json.dumps(view, ensure_ascii=False, indent=2, sort_keys=True)}\n\n"
            "Answer with the JSON fields qc_claim, outcome, outcome_basis, deciding_rules, other_relevant_rules, rule_quotes "
            "(rule, exact text, direction), response_spans and conversation_spans (source, start, end, exact text; offsets in "
            "characters of the given text, end exclusive), context_note and reason. deciding_rules hold rule numbers only.")


def retry_text(failed_checks: Sequence[str], candidate_ids: Sequence[str], guideline: Guideline) -> str:
    """The retry message: the failed check names and the relevant clauses. It never suggests an outcome."""
    clauses = "\n\n".join(f"[{c}] {guideline.clauses[c].text}" for c in candidate_ids)
    return (f"Your previous answer failed these checks: {', '.join(failed_checks)}. Answer again under the same instructions, "
            f"quoting exactly.\n\nThe guideline clauses you may use:\n{clauses}")
