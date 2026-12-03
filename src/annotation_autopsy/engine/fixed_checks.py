"""Post_Judgement fixed rules (Requirements 4.4 to 4.12 and 9.7): pure functions over a Judgement.

The reporting-only and process-only overrides apply only to a non-empty list of deciding rules, so an empty list never
satisfies them by vacuous truth.
"""

from __future__ import annotations

from dataclasses import dataclass

from annotation_autopsy.engine.guideline import SECTION_8_INTRODUCTION
from annotation_autopsy.engine.inputs import InvestigationInput, claimed_answer
from annotation_autopsy.engine.precheck import PROCESS, REPORTING
from annotation_autopsy.engine.prompt import Judgement
from annotation_autopsy.engine.relations import Relations

PERMITTED_PAIRS: dict[str, frozenset[str]] = {
    "supported": frozenset({"rule_applies"}),
    "contradicted": frozenset({"rule_applies", "exception_applies", "misdescription"}),
    "conflicting_or_ambiguous": frozenset({"opposing_rules", "vague_wording"}),
    "insufficient_evidence": frozenset({"no_rule_decides"}),
}


class InvariantBroken(AssertionError):
    """A final case record holds a pair the table forbids. A bug: the run stops."""


@dataclass(frozen=True)
class Override:
    kind: str  # reporting_category_only or process_rule_only
    deciding_clauses: tuple[str, ...]


def is_operational(rule: str) -> bool:
    """A numbered rule of sections 2 to 6 that is not a reporting category."""
    return rule[:1] in "23456" and rule not in REPORTING


def override(j: Judgement) -> Override | None:
    rules = j.deciding_rules
    if rules and all(r in REPORTING for r in rules):
        return Override("reporting_category_only", ("1.7", "7.5"))
    if rules and all(r in PROCESS for r in rules):
        return Override("process_rule_only", (SECTION_8_INTRODUCTION, *dict.fromkeys(rules)))
    return None


def empty_list_problem(j: Judgement) -> str | None:
    if not j.deciding_rules and not (j.outcome == "insufficient_evidence" and j.outcome_basis == "no_rule_decides"):
        return "empty_deciding_rules"
    return None


def pair_problem(outcome: str, basis: str) -> str | None:
    return None if basis in PERMITTED_PAIRS[outcome] else "outcome_basis_pair"


def assert_final_pair(outcome: str, basis: str) -> None:
    """Requirement 4.12: checked immediately before any case record is written, on every path."""
    if basis not in PERMITTED_PAIRS.get(outcome, frozenset()):
        raise InvariantBroken(f"final record holds the forbidden pair {outcome} / {basis}")


def exception_direction(item: InvestigationInput, relations: Relations, rule: str) -> str:
    """The direction of an applied exception, computed in code (design, finding directions)."""
    entry = relations.exception(rule)
    claimed = claimed_answer(item)
    if entry is None or claimed is None:
        return "context_only"
    return "supports_reviewer_reason" if entry.implied_answer == claimed else "contradicts_reviewer_reason"


def _quoted(j: Judgement, rule: str) -> bool:
    return any(q.rule == rule for q in j.rule_quotes)


def relation_problems(j: Judgement, item: InvestigationInput, relations: Relations) -> list[str]:
    """Requirements 4.7 to 4.9 and the direction checks of 9.7."""
    problems: list[str] = []
    listed_exceptions = [r for r in j.deciding_rules if relations.exception(r) is not None]
    if j.outcome_basis == "exception_applies" and not listed_exceptions:
        problems.append("exception_not_listed")
    for r in listed_exceptions:
        expected = exception_direction(item, relations, r)
        if any(q.rule == r and q.direction != expected for q in j.rule_quotes) and expected != "context_only":
            problems.append("exception_direction")
    if j.outcome_basis == "opposing_rules":
        pairs = [p for p in relations.opposing() if p <= set(j.deciding_rules)]
        ok = False
        for pair in pairs:
            a, b = sorted(pair)
            not_exception = (a, b) not in relations.exception_pairs() and (b, a) not in relations.exception_pairs()
            directions = {q.direction for q in j.rule_quotes if q.rule in pair}
            if not_exception and _quoted(j, a) and _quoted(j, b) and j.response_spans \
                    and directions == {"supports_reviewer_reason", "contradicts_reviewer_reason"}:
                ok = True
        if not ok:
            problems.append("opposing_pair")
    if j.outcome_basis == "vague_wording":
        phrase_found = any(p in q.text for q in j.rule_quotes if q.rule in j.deciding_rules for p in relations.phrases(q.rule))
        if not (phrase_found and j.response_spans and (j.context_note or "").strip()):
            problems.append("vague_wording")
        if any(q.direction != "context_only" for q in j.rule_quotes for p in relations.phrases(q.rule) if p in q.text):
            problems.append("ambiguous_wording_direction")
    return problems


def route_problems(j: Judgement, relations: Relations) -> list[str]:
    """Requirements 4.10 and 4.11, with at least one finding in the outcome's own direction."""
    problems: list[str] = []
    if j.outcome == "supported":
        if not (any(is_operational(r) and _quoted(j, r) for r in j.deciding_rules) and j.response_spans):
            problems.append("affirm_route")
        if not any(q.direction == "supports_reviewer_reason" and q.rule in j.deciding_rules for q in j.rule_quotes):
            problems.append("affirm_direction")
    if j.outcome == "contradicted":
        if j.outcome_basis == "misdescription":
            if not (j.conversation_spans or j.response_spans):
                problems.append("refute_route")
        else:
            usable = [r for r in j.deciding_rules if (is_operational(r) or relations.exception(r)) and _quoted(j, r)]
            if not (usable and j.response_spans):
                problems.append("refute_route")
            if not any(q.direction == "contradicts_reviewer_reason" and q.rule in j.deciding_rules for q in j.rule_quotes):
                problems.append("refute_direction")
    return problems
