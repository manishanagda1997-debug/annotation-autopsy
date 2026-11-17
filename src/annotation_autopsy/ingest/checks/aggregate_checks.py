"""Aggregate checks: recomputed aggregates must equal the recorded ones in every cohort (Requirement 9).

A check fails when any row differs or any row cannot be compared. Recorded
values are never corrected.
"""

from __future__ import annotations

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.checks.base import CheckResult, fail_missing_columns, missing_columns, status_of
from annotation_autopsy.ingest.mapping import FieldMapping
from annotation_autopsy.reference.aggregate_compare import (
    AGGREGATE_COLUMNS,
    ColumnComparison,
    aggregate_inputs,
    compare_by_cohort,
)
from annotation_autopsy.reference.cohorts import COHORT_NAMES, CohortSet

REQUIREMENTS = ("9.5", "9.6", "9.7", "9.8", "9.9", "9.10", "9.11")


def _summary(c: ColumnComparison) -> dict[str, int]:
    return {"differing": c.differing_count, "not_comparable": len(c.not_comparable)}


def _details(c: ColumnComparison) -> dict[str, object]:
    return {
        "compared_rows": c.compared_rows,
        "differing_row_ids": list(c.differing_row_ids),
        "not_comparable": [{"row_id": n.row_id, "fields": list(n.fields)} for n in c.not_comparable],
    }


def check_aggregates(df: pd.DataFrame, mapping: FieldMapping, cohorts: CohortSet | None) -> list[CheckResult]:
    """One check per aggregate column, expecting 0 differing and 0 not-comparable rows per cohort."""
    zero = {name: {"differing": 0, "not_comparable": 0} for name in COHORT_NAMES}
    check_names = [f"aggregates.{c}" for c in AGGREGATE_COLUMNS]
    groups = aggregate_inputs(mapping)
    required = (names.ROW_ID, names.RATER_ID, *AGGREGATE_COLUMNS, *groups.inputs_of(names.Q_OVERALL))
    missing = missing_columns(df, required)
    if missing:
        return [fail_missing_columns(n, REQUIREMENTS, missing) for n in check_names]
    if cohorts is None:
        return [CheckResult(n, REQUIREMENTS, "fail", zero, None, {"reason": "cohort file missing or unreadable"}) for n in check_names]
    by_cohort = compare_by_cohort(df, groups, cohorts)
    results = []
    for column, name in zip(AGGREGATE_COLUMNS, check_names):
        observed = {cohort: _summary(by_cohort[cohort][column]) for cohort in COHORT_NAMES}
        details = {cohort: _details(by_cohort[cohort][column]) for cohort in COHORT_NAMES}
        results.append(CheckResult(name, REQUIREMENTS, status_of(observed == zero), zero, observed, details))
    return results