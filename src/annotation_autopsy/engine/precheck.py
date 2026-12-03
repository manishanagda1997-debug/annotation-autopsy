"""Pre_Judgement_Checks (Requirement 4.1 to 4.3): run in code on the input before any model call. They record findings
and feed the Rule_Candidates; they never choose a deciding rule or an outcome."""

from __future__ import annotations

import re
from dataclasses import dataclass

from annotation_autopsy.engine.guideline import Guideline

CITATION = re.compile(r"\b[1-8]\.[0-9]{1,2}(?:\([a-d]\))?")
REPORTING = ("2.11", "3.3", "6.5")
PROCESS = ("8.1", "8.2")


@dataclass(frozen=True)
class Prechecks:
    guideline_found: bool
    missing_cited_rules: tuple[str, ...]
    cited_reporting_categories: tuple[str, ...]
    cited_process_rules: tuple[str, ...]


def cited_rules(qc_reason: str) -> list[str]:
    return list(dict.fromkeys(CITATION.findall(qc_reason)))


def guideline_found(requested_version: str | None, manifest: dict[str, dict[str, str]]) -> bool:
    """Requirement 4.1: the case's version is in the (already validated) manifest; no fallback to another version."""
    return requested_version is not None and requested_version in manifest


def prechecks(qc_reason: str, guideline: Guideline, found: bool = True) -> Prechecks:
    cited = cited_rules(qc_reason)
    return Prechecks(guideline_found=found,
                     missing_cited_rules=tuple(r for r in cited if r not in guideline.clauses),
                     cited_reporting_categories=tuple(r for r in cited if r in REPORTING),
                     cited_process_rules=tuple(r for r in cited if r in PROCESS))
