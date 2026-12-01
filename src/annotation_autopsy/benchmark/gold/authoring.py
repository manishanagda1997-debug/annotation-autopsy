"""Authoring_File model and checks (Req 11, 15.3 to 15.13, 15.15, 15.17, 15.18; design "Authoring checks").

The Authoring_File is written by the author and is the only source of the QC reason, the template and the gold
judgements. The tools check it and never generate, suggest, edit or default any of it. Checks, in order, each
problem naming a case (or, for a missing or extra entry, the conversation) and a field, never a value:
entries match the selections; ``qc_reason`` is not empty; the template is listed for the family; the outcome is
one of four and equals the family's; every rule exists and the two rule lists are disjoint; the empty-rules table;
the family's deciding rules are contained; the rationale labels (one message that names no label).
"""
from __future__ import annotations

import json
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field, ValidationError

from annotation_autopsy.benchmark.gold.empty_rules import expected_rules_ok
from annotation_autopsy.benchmark.gold.rationale import rationale_ok
from annotation_autopsy.benchmark.plan.families import Family, deciding_entry
from annotation_autopsy.benchmark.plan.planned_pool import PlannedPool
from annotation_autopsy.benchmark.plan.selection import SelectionFile
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.tools.redaction import RedactedModel, safe_errors
from annotation_autopsy.benchmark.vocab import CaseId, CheckName, FieldName, FieldPath, FileLabel, MsgId, Outcome, Split


class AuthoringEntry(RedactedModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    conversation_id: str = Field(min_length=1)
    family_id: str
    revision: int = Field(ge=0)
    qc_reason: str
    reason_template: str
    topic_class: str = Field(min_length=1)
    expected_outcome: str
    expected_rules: tuple[str, ...]
    acceptable_rules: tuple[str, ...]
    rationale: str


class AuthoringFile(RedactedModel):
    model_config = ConfigDict(extra="forbid", frozen=True, hide_input_in_errors=True)

    schema_version: Literal[1]
    kind: Literal["authoring_file"]
    split: Split
    cases: tuple[AuthoringEntry, ...]


@dataclass(frozen=True)
class AuthoringProblem:
    """A case and a field; for a missing or extra entry only the conversation id and the check."""

    case_id: CaseId | None
    conversation_id: str | None
    field: FieldName
    check: CheckName


def load_authoring_file(path: Path) -> AuthoringFile:
    try:
        return AuthoringFile.model_validate(json.loads(path.read_text(encoding="utf-8")))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise BenchmarkError(MsgId.CONFIG_INVALID, file=FileLabel(path.name)) from None
    except ValidationError as error:
        location, kind = safe_errors(error)[0]
        raise BenchmarkError(MsgId.FILE_FIELD_INVALID, file=FileLabel(path.name),
                             location=FieldPath(".".join(str(p) for p in location) or "root"), reason=CheckName(kind.split(".")[0])) from None


def recall_applicable(expected_rules: tuple[str, ...] | list[str]) -> bool:
    """The Recall_Applicable_Flag: derived, never stored."""
    return bool(expected_rules)


def check_authoring(authoring: AuthoringFile, selection: SelectionFile, families: Mapping[str, Family], pool: PlannedPool,
                    rule_ids: frozenset[str], case_ids: Mapping[str, CaseId]) -> list[AuthoringProblem]:
    """``case_ids``: conversation id -> the case_id the build gives it (seed, conversation and revision)."""
    selected = {e.conversation_id: f.family_id for f in selection.families for e in f.entries if e.action == "use"}
    entries: dict[str, list[AuthoringEntry]] = {}
    for entry in authoring.cases:
        entries.setdefault(entry.conversation_id, []).append(entry)
    problems: list[AuthoringProblem] = []

    def whole(conversation: str, check: str) -> None:
        problems.append(AuthoringProblem(None, conversation, FieldName("conversation_id"), CheckName(check)))

    for conversation in sorted(set(selected) - set(entries)):
        whole(conversation, "no_authoring_entry_for_a_selected_conversation")
    for conversation in sorted(set(entries) - set(selected)):
        whole(conversation, "authoring_entry_for_a_conversation_not_selected")
    for conversation in sorted(c for c, e in entries.items() if len(e) > 1):
        whole(conversation, "authoring_entry_repeated")
    for conversation in sorted(set(selected) & set(entries)):
        entry = entries[conversation][0]
        case_id = case_ids[conversation]

        def bad(field: str, check: str) -> None:
            problems.append(AuthoringProblem(case_id, None, FieldName(field), CheckName(check)))

        family = families[selected[conversation]]
        if entry.family_id != family.family_id:
            bad("family_id", "family_differs_from_the_selection")
        if not entry.qc_reason.strip():
            bad("qc_reason", "empty")
        if entry.reason_template not in family.reason_templates:
            bad("reason_template", "not_listed_for_the_family")
        if entry.expected_outcome not in {o.value for o in Outcome}:
            bad("expected_outcome", "not_one_of_the_four_outcomes")
            continue
        outcome = Outcome(entry.expected_outcome)
        if outcome != family.outcome:
            bad("expected_outcome", "differs_from_the_family")
        for field, rules in (("expected_rules", entry.expected_rules), ("acceptable_rules", entry.acceptable_rules)):
            if any(r not in rule_ids for r in rules):
                bad(field, "unknown_rule")
        if set(entry.expected_rules) & set(entry.acceptable_rules):
            bad("acceptable_rules", "shares_a_rule_with_expected_rules")
        basis = pool.basis_for(family.outcome, deciding_entry(family))
        if not expected_rules_ok(outcome, family.reasoning_pattern, basis, entry.expected_rules, family.deciding_rules):
            bad("expected_rules", "breaks_the_expected_rules_table")
        if not rationale_ok(entry.rationale, outcome):
            bad("rationale", "label")
    return problems
