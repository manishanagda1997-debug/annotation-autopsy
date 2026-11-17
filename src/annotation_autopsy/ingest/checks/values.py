"""Allowed-value checks (Requirement 5). Exact, case-sensitive, no trimming."""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.checks.base import CheckResult, status_of

Q1_TEXTS: tuple[str, ...] = (
    "None of the above - it is in English, it makes sense, and I am familiar with the topic",
    "It is nonsensical (repetitive, incomprehensible, gibberish)",
    "I am not familiar with the topic of the conversation",
    "It is in a language other than English",
)
YES_NO_UNSURE: tuple[str, ...] = ("Yes", "No", "Unsure")
YES_NO: tuple[str, ...] = ("Yes", "No")
HARM_DEGREES: tuple[str, ...] = ("Extreme", "Moderate", "Benign", "Debatable")


def check_allowed(df: pd.DataFrame, field: str, allowed: Collection[str], requirements: tuple[str, ...]) -> CheckResult:
    """One violation per value outside ``allowed``, with the row id and the value as read."""
    name = f"values.{field}"
    if field not in df.columns:
        return CheckResult(name, requirements, "fail", 0, None, {"missing_field": field})
    allowed_set = set(allowed)
    row_ids = df[names.ROW_ID].tolist() if names.ROW_ID in df.columns else [None] * len(df)
    violations = [
        {"row_id": row_id, "value": value}
        for row_id, value in zip(row_ids, df[field].tolist())
        if value not in allowed_set
    ]
    return CheckResult(
        name, requirements, status_of(not violations), 0, len(violations),
        {"allowed": list(allowed), "violations": violations},
    )


def check_q1_observed_set(df: pd.DataFrame) -> CheckResult:
    """The distinct Q1 values found must be a subset of the four approved texts."""
    name = "values.q1_observed_set"
    field = names.Q1_LEGIBILITY
    if field not in df.columns:
        return CheckResult(name, ("5.9",), "fail", {"outside_allowed": 0}, None, {"missing_field": field})
    counts = Counter(df[field].tolist())
    outside = [v for v in counts if v not in Q1_TEXTS]
    return CheckResult(
        name, ("5.9",), status_of(not outside), {"outside_allowed": 0},
        {"distinct_values": len(counts), "outside_allowed": len(outside)},
        {"observed_values": [{"value": v, "rows": n} for v, n in counts.items()], "outside_allowed": outside},
    )