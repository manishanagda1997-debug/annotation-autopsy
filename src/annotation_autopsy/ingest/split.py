"""Split the rater attribute columns off the loaded table.

The five rater attribute columns are separated before anything else uses the
table. Their only consumer in stage 2 is the per-rater consistency check, which
reports rater IDs and field names, never attribute values. The operational
frame returned here never contains these columns.
"""

from __future__ import annotations

from dataclasses import dataclass

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.checks.base import CheckResult, fail_missing_columns, missing_columns, status_of

DEMOGRAPHIC_FIELDS: tuple[str, ...] = (
    "rater_gender",
    "rater_race",
    "rater_raw_race",
    "rater_age",
    "rater_education",
)
CHECK_NAME = "demographics.consistent_per_rater"
CHECK_REQUIREMENTS = ("12.3", "12.4")


class SplitError(Exception):
    """The table lacks a column the split needs."""


@dataclass(frozen=True)
class DemographicInconsistency:
    rater_id: str
    fields: tuple[str, ...]  # field names only, no values


def _require(df: pd.DataFrame) -> None:
    missing = missing_columns(df, (names.RATER_ID, *DEMOGRAPHIC_FIELDS))
    if missing:
        raise SplitError("missing columns: " + ", ".join(missing))


def find_inconsistent_raters(df: pd.DataFrame) -> list[DemographicInconsistency]:
    """Raters with more than one distinct value in any attribute field, in first-appearance order."""
    _require(df)
    counts = df.groupby(names.RATER_ID, sort=False)[list(DEMOGRAPHIC_FIELDS)].nunique()
    result = []
    for rater_id, row in counts.iterrows():
        fields = tuple(f for f in DEMOGRAPHIC_FIELDS if row[f] > 1)
        if fields:
            result.append(DemographicInconsistency(str(rater_id), fields))
    return result


def split_demographics(
    df: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, list[DemographicInconsistency]]:
    """Return (operational frame, one row per consistent rater, inconsistencies).

    Values are never changed. The operational frame keeps every other column in
    its original order and every row in its original order.
    """
    _require(df)
    inconsistent = find_inconsistent_raters(df)
    excluded = {i.rater_id for i in inconsistent}
    operational = df.drop(columns=list(DEMOGRAPHIC_FIELDS)).reset_index(drop=True)
    attributes = df[[names.RATER_ID, *DEMOGRAPHIC_FIELDS]].drop_duplicates(subset=[names.RATER_ID], keep="first")
    attributes = attributes[~attributes[names.RATER_ID].isin(excluded)].reset_index(drop=True)
    return operational, attributes, inconsistent


def check_demographic_consistency(df: pd.DataFrame) -> CheckResult:
    """Pass when every rater has one value per attribute field. Details name raters and fields only."""
    missing = missing_columns(df, (names.RATER_ID, *DEMOGRAPHIC_FIELDS))
    if missing:
        return fail_missing_columns(CHECK_NAME, CHECK_REQUIREMENTS, missing)
    inconsistent = find_inconsistent_raters(df)
    return CheckResult(
        name=CHECK_NAME,
        requirements=CHECK_REQUIREMENTS,
        status=status_of(not inconsistent),
        expected=0,
        observed=len(inconsistent),
        details={"inconsistent_raters": [{"rater_id": i.rater_id, "fields": list(i.fields)} for i in inconsistent]},
    )