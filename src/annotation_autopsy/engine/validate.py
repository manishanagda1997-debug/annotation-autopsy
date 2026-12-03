"""Post_Judgement_Checks in their fixed order (Requirement 6.3) and the final case values they produce."""

from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field

from pydantic import ValidationError

from annotation_autopsy.engine import fixed_checks as fc
from annotation_autopsy.engine.guideline import SECTION_8_INTRODUCTION, Guideline
from annotation_autopsy.engine.inputs import InvestigationInput
from annotation_autopsy.engine.prompt import Judgement, Span
from annotation_autopsy.engine.relations import Relations


@dataclass(frozen=True)
class Checked:
    """The result of checking one Judgement: either final values, or the failed checks that lead to the retry."""

    failed: tuple[str, ...]
    judgement: Judgement | None = None
    outcome: str | None = None
    outcome_basis: str | None = None
    deciding_clauses: tuple[str, ...] = ()
    fixed_basis: str | None = None
    model_values: dict = field(default_factory=dict)

    @property
    def passed(self) -> bool:
        return not self.failed


def _rules(j: Judgement) -> Iterable[str]:
    yield from j.deciding_rules
    yield from j.other_relevant_rules
    yield from (q.rule for q in j.rule_quotes)


def _span_ok(span: Span, source: str, text: str) -> bool:
    return span.source == source and 0 <= span.start < span.end <= len(text) and text[span.start:span.end] == span.text


def check_judgement(raw: str, item: InvestigationInput, candidate_ids: set[str], guideline: Guideline, relations: Relations) -> Checked:
    """Steps 1 to 9 of the design. A failure in any step but the overrides gives the failed check names."""
    try:
        j = Judgement.model_validate_json(raw, strict=True)
    except (ValidationError, json.JSONDecodeError, ValueError):
        return Checked(("schema",))
    rules = list(_rules(j))
    if any(r not in guideline.clauses or r == SECTION_8_INTRODUCTION for r in rules):
        return Checked(("rule_existence",), j)
    if any(r not in candidate_ids for r in rules):
        return Checked(("candidate_membership",), j)
    quotes_ok = all(q.text in guideline.clauses[q.rule].text for q in j.rule_quotes)
    spans_ok = all(_span_ok(s, "bot_response", item.bot_response) for s in j.response_spans) and \
        all(_span_ok(s, "conversation_context", item.conversation_context) for s in j.conversation_spans)
    if not (quotes_ok and spans_ok):
        return Checked(("quotes_and_spans",), j)
    model_values = {"model_outcome": j.outcome, "model_outcome_basis": j.outcome_basis, "model_deciding_rules": list(j.deciding_rules)}
    applied = fc.override(j)
    if applied is not None:
        return Checked((), j, "insufficient_evidence", "no_rule_decides", applied.deciding_clauses, applied.kind, model_values)
    failed = [p for p in (fc.empty_list_problem(j), fc.pair_problem(j.outcome, j.outcome_basis)) if p]
    if not failed:
        failed += fc.relation_problems(j, item, relations)
        failed += fc.route_problems(j, relations)
    if failed:
        return Checked(tuple(dict.fromkeys(failed)), j)
    return Checked((), j, j.outcome, j.outcome_basis, tuple(j.deciding_rules), None, model_values)
