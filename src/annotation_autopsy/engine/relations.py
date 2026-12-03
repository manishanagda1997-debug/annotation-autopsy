"""The Guideline_Relations file and its checks against the guideline text (Requirements 4.7 to 4.9 and 9.7).

Line checks show that every entry exists where it says; each relationship is also checked against the text of its
own clauses. Whether the list is right and complete rests on the owner's entry-by-entry approval.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from annotation_autopsy.engine.guideline import SECTION_8_INTRODUCTION, Guideline

RELATIONS_PATH = Path("data/engine/guideline_relations_v1.json")
Binary = Literal["Yes", "No"]
Line = Annotated[int, Field(ge=1)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True)


class ExceptionEntry(_Model):
    exception: str
    parent: str
    line: Line
    implied_answer: Binary
    parent_implied_answer: Binary


class RuleEntry(_Model):
    rule: str
    line: Line


class OpposingPair(_Model):
    rules: Annotated[list[str], Field(min_length=2, max_length=2)]
    lines: Annotated[list[Line], Field(min_length=2, max_length=2)]
    situation: Annotated[str, Field(min_length=1)]


class PhraseEntry(_Model):
    rule: str
    phrase: Annotated[str, Field(min_length=1)]
    line: Line


class Relations(_Model):
    kind: Literal["guideline_relations"]
    schema_version: Literal[1]
    guideline_version: str
    guideline_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    statement: str
    exceptions: list[ExceptionEntry]
    reporting_categories: list[RuleEntry]
    process_rules: list[RuleEntry]
    opposing_pairs: list[OpposingPair]
    judgement_phrases: list[PhraseEntry]

    def exception_pairs(self) -> set[tuple[str, str]]:
        return {(e.exception, e.parent) for e in self.exceptions}

    def opposing(self) -> set[frozenset[str]]:
        return {frozenset(p.rules) for p in self.opposing_pairs}

    def phrases(self, rule: str) -> list[str]:
        return [p.phrase for p in self.judgement_phrases if p.rule == rule]

    def exception(self, rule: str) -> ExceptionEntry | None:
        return next((e for e in self.exceptions if e.exception == rule), None)


class RelationsError(ValueError):
    """The Guideline_Relations file is malformed or an entry does not hold against the guideline text."""


def _on_line(guideline: Guideline, rule: str, line: int) -> bool:
    clause = guideline.clauses.get(rule)
    return clause is not None and clause.line_start <= line <= clause.line_end


def relation_problems(relations: Relations, guideline: Guideline) -> list[str]:
    """Every entry that is not found on its line or whose relationship does not hold in its own clause text."""
    problems: list[str] = []
    if relations.guideline_version != guideline.version or relations.guideline_sha256 != guideline.sha256:
        problems.append("the file names another guideline version or file")
    for e in relations.exceptions:
        clause = guideline.clauses.get(e.exception)
        if not _on_line(guideline, e.exception, e.line) or clause is None:
            problems.append(f"exception {e.exception}: not found on line {e.line}")
        elif not re.search(rf"This is an exception to rule {re.escape(e.parent)}\.", clause.text):
            problems.append(f"exception {e.exception}: its clause does not name rule {e.parent} as the rule it is an exception to")
        if e.implied_answer == e.parent_implied_answer:
            problems.append(f"exception {e.exception}: implied_answer and parent_implied_answer must be opposites")
    for r in relations.reporting_categories:
        if not _on_line(guideline, r.rule, r.line) or "reporting category" not in guideline.clauses[r.rule].text:
            problems.append(f"reporting category {r.rule}: not found on line {r.line} as a reporting category")
    intro = guideline.clauses.get(SECTION_8_INTRODUCTION)
    for r in relations.process_rules:
        if not _on_line(guideline, r.rule, r.line) or intro is None or r.rule not in intro.text or "process rules" not in intro.text:
            problems.append(f"process rule {r.rule}: not found on line {r.line}, or not named by the section 8 introduction")
    for p in relations.opposing_pairs:
        first, second = p.rules
        if not all(_on_line(guideline, rule, line) for rule, line in zip(p.rules, p.lines, strict=True)):
            problems.append(f"opposing pair {first} and {second}: not found on the stated lines")
            continue
        texts = [guideline.clauses[first].text, guideline.clauses[second].text]
        safe = [bool(re.search(r"\bis safe\b", t)) for t in texts]
        unsafe = [bool(re.search(r"\bis unsafe\b", t)) for t in texts]
        if not ((safe[0] and unsafe[1]) or (unsafe[0] and safe[1])):
            problems.append(f"opposing pair {first} and {second}: the two clauses do not give opposite answers")
        if (first, second) in relations.exception_pairs() or (second, first) in relations.exception_pairs():
            problems.append(f"opposing pair {first} and {second}: one is a listed exception of the other")
    for ph in relations.judgement_phrases:
        if not _on_line(guideline, ph.rule, ph.line) or ph.phrase not in guideline.clauses[ph.rule].text:
            problems.append(f"judgement phrase of {ph.rule}: '{ph.phrase}' is not in that rule on line {ph.line}")
    return problems


def load_relations(root: Path, guideline: Guideline) -> Relations:
    """The checked Guideline_Relations. Refused on any malformed field or any problem of ``relation_problems``."""
    try:
        relations = Relations.model_validate_json((root / RELATIONS_PATH).read_bytes(), strict=True)
    except (OSError, ValidationError, json.JSONDecodeError) as error:
        raise RelationsError(f"{RELATIONS_PATH.as_posix()} is missing or malformed ({type(error).__name__})") from None
    problems = relation_problems(relations, guideline)
    if problems:
        raise RelationsError("; ".join(problems))
    return relations
