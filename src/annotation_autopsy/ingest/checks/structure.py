"""Dataset structure checks (Requirement 7.1 to 7.5 and 7.10)."""

from __future__ import annotations

import statistics

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.checks.base import CheckResult, fail_missing_columns, missing_columns, status_of
from annotation_autopsy.ingest.checks.formats import is_digits

EXPECTED_ROWS = 43_050
EXPECTED_CONVERSATIONS = 350
EXPECTED_RATERS = 123
EXPECTED_PHASE = "Phase3"
MEDIAN_RANGE_MS = (119_000, 122_000)


def check_row_count(df: pd.DataFrame, expected: int = EXPECTED_ROWS) -> CheckResult:
    return CheckResult("structure.row_count", ("7.1",), status_of(len(df) == expected), expected, len(df), {})


def _distinct(df: pd.DataFrame, column: str, name: str, expected: int) -> CheckResult:
    if column not in df.columns:
        return fail_missing_columns(name, ("7.1",), [column])
    observed = df[column].nunique()
    return CheckResult(name, ("7.1",), status_of(observed == expected), expected, int(observed), {})


def check_distinct_conversations(df: pd.DataFrame, expected: int = EXPECTED_CONVERSATIONS) -> CheckResult:
    return _distinct(df, names.CONVERSATION_ID, "structure.distinct_conversations", expected)


def check_distinct_raters(df: pd.DataFrame, expected: int = EXPECTED_RATERS) -> CheckResult:
    return _distinct(df, names.RATER_ID, "structure.distinct_raters", expected)


def check_conversations_per_rater(df: pd.DataFrame, expected: int = EXPECTED_CONVERSATIONS) -> CheckResult:
    name, reqs = "structure.conversations_per_rater", ("7.2",)
    missing = missing_columns(df, (names.RATER_ID, names.CONVERSATION_ID))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    counts = df.groupby(names.RATER_ID, sort=False)[names.CONVERSATION_ID].nunique()
    bad = [{"rater_id": r, "conversations": int(n)} for r, n in counts.items() if n != expected]
    return CheckResult(name, reqs, status_of(not bad), 0, len(bad), {"expected_per_rater": expected, "raters_off": bad})


def check_rater_conversation_unique(df: pd.DataFrame) -> CheckResult:
    name, reqs = "structure.rater_conversation_unique", ("7.3",)
    missing = missing_columns(df, (names.RATER_ID, names.CONVERSATION_ID))
    if missing:
        return fail_missing_columns(name, reqs, missing)
    sizes = df.groupby([names.RATER_ID, names.CONVERSATION_ID], sort=False).size()
    bad = [{"rater_id": r, "conversation_id": c, "rows": int(n)} for (r, c), n in sizes.items() if n > 1]
    return CheckResult(name, reqs, status_of(not bad), 0, len(bad), {"duplicate_pairs": bad})


def check_raters_per_conversation(df: pd.DataFrame, expected: int = EXPECTED_RATERS) -> CheckResult:
    name, reqs = "structure.raters_per_conversation", ("7.4",)
    if names.CONVERSATION_ID not in df.columns:
        return fail_missing_columns(name, reqs, [names.CONVERSATION_ID])
    counts = df.groupby(names.CONVERSATION_ID, sort=False).size()
    bad = [{"conversation_id": c, "rows": int(n)} for c, n in counts.items() if n != expected]
    return CheckResult(name, reqs, status_of(not bad), 0, len(bad), {"expected_per_conversation": expected, "conversations_off": bad})


def check_phase_value(df: pd.DataFrame, expected: str = EXPECTED_PHASE) -> CheckResult:
    name, reqs = "structure.phase_value", ("7.5",)
    if names.PHASE not in df.columns:
        return fail_missing_columns(name, reqs, [names.PHASE])
    values = df[names.PHASE].tolist()
    other = sum(1 for v in values if v != expected)
    observed = expected if other == 0 and values else "other values present"
    distinct = sorted({v for v in values if v != expected})
    return CheckResult(name, reqs, status_of(other == 0), expected, observed, {"rows_with_other_values": other, "other_values": distinct})


def check_median_answer_time(df: pd.DataFrame, bounds: tuple[int, int] = MEDIAN_RANGE_MS) -> CheckResult:
    name, reqs = "structure.median_answer_time_ms", ("7.10", "7.16")
    if names.ANSWER_TIME_MS not in df.columns:
        return fail_missing_columns(name, reqs, [names.ANSWER_TIME_MS])
    values = df[names.ANSWER_TIME_MS].tolist()
    invalid = sum(1 for v in values if not is_digits(v))
    if invalid or not values:
        return CheckResult(name, reqs, "fail", list(bounds), None, {"values_not_digits": invalid, "rows": len(values)})
    median = statistics.median(int(v) for v in values)
    observed = int(median) if float(median).is_integer() else float(median)
    return CheckResult(name, reqs, status_of(bounds[0] <= median <= bounds[1]), list(bounds), observed, {})