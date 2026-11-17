"""Format checks for answer_timestamp and answer_time_ms (Requirement 6).

Original values are never changed. The UTC conversion is used only to show the
observed bounds. No timing analysis is done here.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Literal

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.checks.base import CheckResult, status_of

DIGITS = re.compile(r"[0-9]+")
EXPECTED_MIN_EPOCH = 1_670_471_198  # 2022-12-08 03:46:38 UTC
EXPECTED_MAX_EPOCH = 1_673_300_379  # 2023-01-09 21:39:39 UTC


def is_digits(value: str) -> bool:
    """ASCII digits only. ``str.isdigit`` is not used because it accepts other digit characters."""
    return isinstance(value, str) and DIGITS.fullmatch(value) is not None


def utc_label(epoch: int) -> str:
    try:
        return datetime.fromtimestamp(epoch, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except (OverflowError, OSError, ValueError):
        return str(epoch)


def _row_ids(df: pd.DataFrame) -> list[object]:
    return df[names.ROW_ID].tolist() if names.ROW_ID in df.columns else [None] * len(df)


def check_digits_only(df: pd.DataFrame, field: str, requirements: tuple[str, ...]) -> CheckResult:
    name = f"format.{field}_digits"
    if field not in df.columns:
        return CheckResult(name, requirements, "fail", 0, None, {"missing_field": field})
    bad = [{"row_id": r, "value": v} for r, v in zip(_row_ids(df), df[field].tolist()) if not is_digits(v)]
    return CheckResult(name, requirements, status_of(not bad), 0, len(bad), {"violations": bad})


def check_positive(df: pd.DataFrame, field: str = names.ANSWER_TIME_MS) -> CheckResult:
    """Among digit-valid values, every value must be greater than zero."""
    name = f"format.{field}_positive"
    requirements = ("6.3", "6.4")
    if field not in df.columns:
        return CheckResult(name, requirements, "fail", 0, None, {"missing_field": field})
    pairs = list(zip(_row_ids(df), df[field].tolist()))
    bad = [{"row_id": r, "value": v} for r, v in pairs if is_digits(v) and int(v) == 0]
    skipped = sum(1 for _, v in pairs if not is_digits(v))
    return CheckResult(
        name, requirements, status_of(not bad), 0, len(bad), {"violations": bad, "not_digits_skipped": skipped}
    )


def check_epoch_bound(df: pd.DataFrame, which: Literal["min", "max"]) -> CheckResult:
    """Compare the minimum or maximum digit-valid timestamp with the expected second."""
    name = f"range.answer_timestamp_{which}"
    requirements = ("6.5", "6.6", "6.7", "6.8")
    expected_epoch = EXPECTED_MIN_EPOCH if which == "min" else EXPECTED_MAX_EPOCH
    field = names.ANSWER_TIMESTAMP
    if field not in df.columns:
        return CheckResult(name, requirements, "fail", utc_label(expected_epoch), None, {"missing_field": field})
    values = df[field].tolist()
    valid = [int(v) for v in values if is_digits(v)]
    excluded = len(values) - len(valid)
    if not valid:
        return CheckResult(
            name, requirements, "fail", utc_label(expected_epoch), None,
            {"field": field, "excluded_values": excluded, "reason": "no digit-valid values"},
        )
    observed = min(valid) if which == "min" else max(valid)
    return CheckResult(
        name, requirements, status_of(observed == expected_epoch), utc_label(expected_epoch), utc_label(observed),
        {
            "field": field,
            "expected_epoch_seconds": expected_epoch,
            "observed_epoch_seconds": observed,
            "difference_seconds": observed - expected_epoch,
            "excluded_values": excluded,
        },
    )