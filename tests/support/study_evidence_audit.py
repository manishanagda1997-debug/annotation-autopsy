"""Sentinel values and audits for the Evidence_Summary tests (R10.14, R10.16, design Property 15).

A fixture dataset is built with sentinel row text, worker IDs, row ids and a demographic value.
``find_leaks`` reports every sentinel found in an output text. Sentinels start with ``zq`` and
use hex digits only after it, so they cannot occur in a SHA-256, a path or a fixed label.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, is_study_summary_value
from tests.support.study_loader_env import FileSpec

KINDS: tuple[str, ...] = ("worker_a", "worker_b", "row_id_a", "row_id_b", "text_a", "text_b", "reason", "demographic", "meta")


@dataclass(frozen=True)
class Sentinels:
    values: Mapping[str, str]

    def all(self) -> list[str]:
        return list(self.values.values())


def make_sentinels(tokens: Sequence[str]) -> Sentinels:
    """One sentinel per kind from hex tokens; the kind is part of the value so no two are equal."""
    if len(tokens) < len(KINDS):
        raise ValueError("not enough tokens")
    return Sentinels({kind: f"zq{index}{token}" for index, (kind, token) in enumerate(zip(KINDS, tokens, strict=False))})


def sentinel_ratings(s: Sentinels) -> str:
    """Rows in the shape of the toy fixture, with a sentinel in every column an output could copy."""
    v = s.values
    return (
        "rater,item,kind,answer,label,why,secs,gender,severity,author,meta\n"
        f"{v['worker_a']},{v['row_id_a']},qa,{v['text_a']},yes,{v['reason']},12,{v['demographic']},D-1,alice,{v['meta']}\n"
        f"{v['worker_b']},{v['row_id_b']},qa,{v['text_b']},no,NA,30,{v['demographic']},D-2,bob,m2\n"
    )


def sentinel_files(s: Sentinels) -> list[FileSpec]:
    return [FileSpec("data/ratings.csv", "main", sentinel_ratings(s))]


def leaky_result(s: Sentinels) -> StudyCheckResult:
    """A passing result whose ``details`` hold every sentinel; the builder must drop them."""
    details: JsonValue = {"rows": s.all(), "worker": s.values["worker_a"]}
    return StudyCheckResult("synthetic.leaky_details", ("10.14",), "pass", 2, 2, details, ("synthetic source",))


def find_leaks(text: str, s: Sentinels) -> list[str]:
    """Sentinels that occur in ``text``, sorted."""
    return sorted(value for value in s.all() if value in text)


def non_summary_values(evidence: Mapping[str, JsonValue], allowed: Mapping[str, frozenset[str]]) -> list[str]:
    """Names of checks whose expected or observed value is not a summary value."""
    bad: list[str] = []
    for check in evidence["checks"]:  # type: ignore[union-attr]
        for key in ("expected", "observed"):
            if not is_study_summary_value(check[key], check["name"], allowed):
                bad.append(f"{check['name']}.{key}")
    return bad
