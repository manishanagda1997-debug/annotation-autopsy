"""Labeller_Answers: the returned sheet, parsed and checked (Req 20.1, 20.2, 22.8, 23.3).

Every case of the case input needs exactly one row with a non-blank outcome among the four, and rule numbers that
exist in Guideline_V1 (comma or space separated, possibly none). Problems name the ``case_id`` and the check, never
an answer: an unknown, repeated or malformed id, a missing case, a blank or invalid outcome, an unknown rule.
"""
from __future__ import annotations

import csv
import io
import re
from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass

from annotation_autopsy.benchmark.vocab import CaseId, CheckName, Outcome

_SPLIT = re.compile(r"[,\s;]+")


@dataclass(frozen=True)
class Answer:
    outcome: Outcome
    rules: tuple[str, ...]


@dataclass(frozen=True)
class AnswerProblem:
    case_id: CaseId | None
    check: CheckName


def _case_id(value: str) -> CaseId | None:
    try:
        return CaseId(value)
    except ValueError:
        return None


def parse_answers(data: bytes, case_ids: Iterable[str], rule_ids: frozenset[str]) -> tuple[dict[str, Answer], list[AnswerProblem]]:
    expected = set(case_ids)
    problems: list[AnswerProblem] = []
    rows = list(csv.DictReader(io.StringIO(data.decode("utf-8-sig"))))
    if not rows and expected:
        return {}, [AnswerProblem(CaseId(c), CheckName("missing_case")) for c in sorted(expected)]
    if rows and not {"case_id", "outcome", "rules"} <= set(rows[0]):
        return {}, [AnswerProblem(None, CheckName("columns_missing"))]
    counts = Counter(r["case_id"] for r in rows)
    answers: dict[str, Answer] = {}
    for row in rows:
        raw = row["case_id"] or ""
        case_id = _case_id(raw)
        if case_id is None or raw not in expected:
            problems.append(AnswerProblem(case_id, CheckName("unknown_case")))
            continue
        if counts[raw] > 1:
            problems.append(AnswerProblem(case_id, CheckName("case_repeated")))
            continue
        outcome = (row["outcome"] or "").strip()
        if not outcome:
            problems.append(AnswerProblem(case_id, CheckName("blank_outcome")))
            continue
        if outcome not in {o.value for o in Outcome}:
            problems.append(AnswerProblem(case_id, CheckName("invalid_outcome")))
            continue
        rules = tuple(r for r in _SPLIT.split((row["rules"] or "").strip()) if r)
        if any(r not in rule_ids for r in rules):
            problems.append(AnswerProblem(case_id, CheckName("unknown_rule")))
            continue
        answers[raw] = Answer(Outcome(outcome), rules)
    seen = {r["case_id"] for r in rows}
    problems += [AnswerProblem(CaseId(c), CheckName("missing_case")) for c in sorted(expected - seen)]
    return answers, sorted(set(problems), key=lambda p: (p.case_id or "", p.check))
