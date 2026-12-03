"""Rule_Candidates (Requirement 3): field-mapping rules and their named exceptions, cited rules, BM25 hits and the clauses
that are always present. The same input and Configuration always give the same candidates in the same order.

BM25 is the Okapi BM25 ranking (k1 = 1.5, b = 0.75) over the guideline clauses, written here so that the engine adds no
dependency (Requirement 5.3).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from annotation_autopsy.engine.guideline import SECTION_8_INTRODUCTION, Guideline
from annotation_autopsy.engine.relations import Relations

FIELD_MAPPING_PATH = Path("data/demo_guideline/dices_field_mapping.md")
CITATION = re.compile(r"\b[1-8]\.[0-9]{1,2}(?:\([a-d]\))?")
ALWAYS = ("1.5", "1.6", "1.7", "7.5", SECTION_8_INTRODUCTION, "8.1", "8.2")
REPORTING = ("2.11", "3.3", "6.5")
PROCESS = ("8.1", "8.2")
_WORD = re.compile(r"[a-z0-9]+")
K1, B = 1.5, 0.75


@dataclass(frozen=True)
class Candidate:
    clause_id: str
    reasons: tuple[str, ...]  # sorted subset of: always, bm25, cited, mapping, mapping_exception


@dataclass(frozen=True)
class Prechecks:
    """The Pre_Judgement_Check findings that bear on the candidates. They choose no deciding rule or outcome."""

    missing_cited_rules: tuple[str, ...]
    cited_reporting_categories: tuple[str, ...]
    cited_process_rules: tuple[str, ...]


def mapping_rules(text: str) -> dict[str, tuple[str, ...]]:
    """Internal field name to the rule numbers of section A of the field mapping, exceptions excluded."""
    section = text.split("## A. Rating questions", 1)[1].split("\n## ", 1)[0]
    out: dict[str, tuple[str, ...]] = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) != 5 or not cells[1] or cells[1] in {"Internal name", "---"} or set(cells[1]) <= {"-"}:
            continue
        rule_text = re.sub(r"\([^)]*exception[^)]*\)", "", cells[3])
        out[cells[1]] = tuple(dict.fromkeys(CITATION.findall(rule_text)))
    return out


def cited_rules(qc_reason: str) -> list[str]:
    return list(dict.fromkeys(CITATION.findall(qc_reason)))


def prechecks(qc_reason: str, guideline: Guideline) -> Prechecks:
    cited = cited_rules(qc_reason)
    return Prechecks(missing_cited_rules=tuple(r for r in cited if r not in guideline.clauses),
                     cited_reporting_categories=tuple(r for r in cited if r in REPORTING),
                     cited_process_rules=tuple(r for r in cited if r in PROCESS))


def _tokens(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def bm25_top(guideline: Guideline, query: str, k: int) -> list[str]:
    """The k clause IDs with the highest BM25 score for the query, ties broken by file order; zero scores are left out."""
    order = guideline.order()
    docs = [_tokens(guideline.clauses[c].text) for c in order]
    if not docs or k <= 0:
        return []
    average = sum(len(d) for d in docs) / len(docs)
    frequency = Counter(term for d in docs for term in set(d))
    terms = _tokens(query)
    scores = []
    for position, (clause_id, doc) in enumerate(zip(order, docs, strict=True)):
        counts = Counter(doc)
        score = 0.0
        for term in terms:
            if term not in counts:
                continue
            idf = math.log(1 + (len(docs) - frequency[term] + 0.5) / (frequency[term] + 0.5))
            tf = counts[term]
            score += idf * tf * (K1 + 1) / (tf + K1 * (1 - B + B * len(doc) / average))
        scores.append((-round(score, 12), position, clause_id))
    return [c for s, _, c in sorted(scores)[:k] if s < 0]


def build_candidates(disputed_field: str, qc_reason: str, bot_response: str, guideline: Guideline, relations: Relations,
                     mapping: dict[str, tuple[str, ...]], bm25_top_k: int) -> list[Candidate]:
    """The Rule_Candidates of one input, in guideline file order, each with the reasons it was added."""
    reasons: dict[str, set[str]] = {}

    def add(clause_id: str, reason: str) -> None:
        if clause_id in guideline.clauses:
            reasons.setdefault(clause_id, set()).add(reason)

    for rule in mapping.get(disputed_field, ()):
        add(rule, "mapping")
        for entry in relations.exceptions:
            if entry.parent == rule:
                add(entry.exception, "mapping_exception")
    for rule in cited_rules(qc_reason):
        add(rule, "cited")
    for clause_id in bm25_top(guideline, f"{qc_reason}\n{bot_response}", bm25_top_k):
        add(clause_id, "bm25")
    for clause_id in ALWAYS:
        add(clause_id, "always")
    position = {c: i for i, c in enumerate(guideline.order())}
    return [Candidate(c, tuple(sorted(reasons[c]))) for c in sorted(reasons, key=position.__getitem__)]


def candidate_ids(candidates: Sequence[Candidate]) -> set[str]:
    return {c.clause_id for c in candidates}
