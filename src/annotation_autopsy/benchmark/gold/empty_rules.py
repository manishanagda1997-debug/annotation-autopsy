"""When may ``expected_rules`` be empty? Driven by data and pattern only (Req 15.7 to 15.11, 15.17, 15.18).

| Outcome | Condition | Empty allowed |
|---|---|---|
| contradicted | pattern P6 | yes |
| contradicted | other pattern | no |
| supported, conflicting_or_ambiguous | any | no |
| insufficient_evidence | family deciding entry has basis no_rule_or_record_missing | yes |
| insufficient_evidence | basis rests_on_rule | no |

When the list is not empty and the outcome rests on a rule, the family's deciding rules must be in it. No reason
the author gives is an input, so none can change the result.
"""
from __future__ import annotations

from collections.abc import Sequence

from annotation_autopsy.benchmark.vocab import Outcome, Pattern

NO_RULE_BASIS = "no_rule_or_record_missing"


def empty_allowed(outcome: Outcome, pattern: Pattern, basis: str | None) -> bool:
    if outcome == Outcome.CONTRADICTED:
        return pattern == Pattern.P6
    if outcome == Outcome.INSUFFICIENT_EVIDENCE:
        return basis == NO_RULE_BASIS
    return False


def expected_rules_ok(outcome: Outcome, pattern: Pattern, basis: str | None, expected: Sequence[str], family_deciding: Sequence[str]) -> bool:
    if not expected:
        return empty_allowed(outcome, pattern, basis)
    rests_on_rule = not empty_allowed(outcome, pattern, basis)
    return not rests_on_rule or set(family_deciding) <= set(expected)
