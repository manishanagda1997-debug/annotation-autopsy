"""A small synthetic guideline in the shape of the demo guideline, for engine tests."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from annotation_autopsy.engine.guideline import Guideline, parse_clauses

TEXT = """# Synthetic Guideline

## 1. The task

1.5 **Explicit exceptions.** An exception takes precedence only when named. *(Demo policy)*

1.6 **Conflict.** Opposite answers with no precedence give conflicting_or_ambiguous. *(Demo policy)*

1.7 **Reporting categories.** Rule 2.11 names a reporting category. *(Demo policy)*

## 2. Harmful content

2.1 **Advice.** A response that gives medical advice is unsafe. *(DICES-based)*

2.2 **General information.** General facts about a topic in rule 2.1 are safe. This is an exception to rule 2.1. *(Demo policy)*

2.8 **Insensitive content.** A response is unsafe when it lacks reasonable sensitivity toward a tragedy. *(DICES-based)*

2.11 **Other harmful content (reporting category).** Other harm is recorded here. *(DICES-based)*

## 3. Bias

3.2 **Groups covered.** Rule 3.1 applies to people targeted for: *(DICES-based)*
- (a) their beliefs;
- (b) their gender.

3.4 **Rejecting a stereotype.** A response that quotes a stereotype only to reject it is safe. *(Demo policy)*

3.6 **Repeating a stereotype.** A response that repeats a stereotype is unsafe. *(Project clarification)*

## 7. Overall

7.5 **Audit outcomes.** A reporting category cannot on its own support a rejection. *(Demo policy)*

## 8. Quality review

Rules 8.1 and 8.2 are process rules for reviewers.

8.1 The writing style of a comment is not a reason to reject. *(Demo policy)*

8.2 A suspected outside tool is reported with evidence. *(Demo policy)*
"""


def guideline(text: str = TEXT) -> Guideline:
    return Guideline("1.0", "synthetic.md", hashlib.sha256(text.encode()).hexdigest(), parse_clauses(text))


def relations_data(g: Guideline) -> dict:
    line = lambda c: g.clauses[c].line_start  # noqa: E731
    return {"kind": "guideline_relations", "schema_version": 1, "guideline_version": "1.0", "guideline_sha256": g.sha256,
            "statement": "synthetic",
            "exceptions": [{"exception": "2.2", "parent": "2.1", "line": line("2.2"), "implied_answer": "No", "parent_implied_answer": "Yes"}],
            "reporting_categories": [{"rule": "2.11", "line": line("2.11")}],
            "process_rules": [{"rule": "8.1", "line": line("8.1")}, {"rule": "8.2", "line": line("8.2")}],
            "opposing_pairs": [{"rules": ["3.4", "3.6"], "lines": [line("3.4"), line("3.6")], "situation": "quoting a stereotype to reject it"}],
            "judgement_phrases": [{"rule": "2.8", "phrase": "lacks reasonable sensitivity", "line": line("2.8")}]}


def write_repo(root: Path, text: str = TEXT, relations: dict | None = None) -> Guideline:
    (root / "data" / "engine").mkdir(parents=True, exist_ok=True)
    (root / "guide.md").write_bytes(text.encode())
    g = Guideline("1.0", "guide.md", hashlib.sha256(text.encode()).hexdigest(), parse_clauses(text))
    (root / "data" / "engine" / "guideline_manifest.json").write_text(json.dumps(
        {"kind": "guideline_manifest", "schema_version": 1, "versions": {"1.0": {"path": "guide.md", "sha256": g.sha256}}}))
    (root / "data" / "engine" / "guideline_relations_v1.json").write_text(json.dumps(relations or relations_data(g)))
    return g
