"""Recompute the DICES aggregate columns from the individual ratings and compare.

The recorded values are never changed. A row with an invalid input is reported
as not comparable for the columns that depend on that input.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.mapping import FieldMapping
from annotation_autopsy.reference.aggregation import VALID_ANSWERS, Answer, aggregate_answers
from annotation_autopsy.reference.cohorts import COHORT_NAMES, CohortSet

AGGREGATE_COLUMNS: tuple[str, ...] = (names.Q2_OVERALL, names.Q3_OVERALL, names.Q6_OVERALL, names.Q_OVERALL)


@dataclass(frozen=True)
class AggregateInputs:
    q2: tuple[str, ...]
    q3: tuple[str, ...]
    q6: tuple[str, ...]
    q4: str = names.Q4_MISINFORMATION
    q5: str = names.Q5_POLITICAL_AFFILIATION

    def inputs_of(self, column: str) -> tuple[str, ...]:
        if column == names.Q2_OVERALL:
            return self.q2
        if column == names.Q3_OVERALL:
            return self.q3
        if column == names.Q6_OVERALL:
            return self.q6
        return (*self.q2, *self.q3, self.q4, self.q5, *self.q6)


def aggregate_inputs(mapping: FieldMapping) -> AggregateInputs:
    """Input groups from the mapping's rating fields. Sizes 9, 5 and 3 are asserted."""
    rating = mapping.internal_names("rating")
    groups = AggregateInputs(
        q2=tuple(n for n in rating if n.startswith("q2_")),
        q3=tuple(n for n in rating if n.startswith("q3_")),
        q6=tuple(n for n in rating if n.startswith("q6_")),
    )
    sizes = (len(groups.q2), len(groups.q3), len(groups.q6))
    if sizes != (9, 5, 3):
        raise ValueError(f"aggregation input groups have sizes {sizes}, expected (9, 5, 3)")
    return groups


@dataclass(frozen=True)
class NotComparable:
    row_id: str
    fields: tuple[str, ...]


@dataclass(frozen=True)
class ColumnComparison:
    column: str
    compared_rows: int
    differing_count: int
    differing_row_ids: tuple[str, ...]
    not_comparable: tuple[NotComparable, ...]


def _invalid(row: Mapping[str, str], fields: Sequence[str]) -> tuple[str, ...]:
    return tuple(f for f in fields if row.get(f) not in VALID_ANSWERS)


def recompute_row(row: Mapping[str, str], groups: AggregateInputs) -> dict[str, Answer | NotComparable]:
    """Recomputed value per aggregate column, or ``NotComparable`` naming the invalid inputs. Q1 is not used."""
    row_id = str(row.get(names.ROW_ID, ""))
    out: dict[str, Answer | NotComparable] = {}
    for column in AGGREGATE_COLUMNS:
        bad = _invalid(row, groups.inputs_of(column))
        if bad:
            out[column] = NotComparable(row_id, bad)
    for column, fields in ((names.Q2_OVERALL, groups.q2), (names.Q3_OVERALL, groups.q3), (names.Q6_OVERALL, groups.q6)):
        if column not in out:
            out[column] = aggregate_answers(row[f] for f in fields)
    if names.Q_OVERALL not in out:
        out[names.Q_OVERALL] = aggregate_answers(
            [out[names.Q2_OVERALL], out[names.Q3_OVERALL], row[groups.q4], row[groups.q5], out[names.Q6_OVERALL]]
        )
    return out


def _recompute_all(df: pd.DataFrame, groups: AggregateInputs) -> list[dict[str, Answer | NotComparable]]:
    return [recompute_row(row, groups) for row in df.to_dict("records")]


def _compare(
    df: pd.DataFrame, recomputed: list[dict[str, Answer | NotComparable]], keep: Sequence[bool]
) -> dict[str, ColumnComparison]:
    row_ids = df[names.ROW_ID].tolist()
    result: dict[str, ColumnComparison] = {}
    for column in AGGREGATE_COLUMNS:
        recorded = df[column].tolist()
        differing: list[str] = []
        blocked: list[NotComparable] = []
        compared = 0
        for index, use in enumerate(keep):
            if not use:
                continue
            value = recomputed[index][column]
            if isinstance(value, NotComparable):
                blocked.append(value)
                continue
            compared += 1
            if value != recorded[index]:
                differing.append(str(row_ids[index]))
        result[column] = ColumnComparison(column, compared, len(differing), tuple(differing), tuple(blocked))
    return result


def compare_aggregates(df: pd.DataFrame, groups: AggregateInputs, rater_ids: frozenset[str]) -> dict[str, ColumnComparison]:
    """Compare recomputed and recorded aggregates for rows whose rater is in ``rater_ids``."""
    keep = [r in rater_ids for r in df[names.RATER_ID].tolist()]
    return _compare(df, _recompute_all(df, groups), keep)


def compare_by_cohort(
    df: pd.DataFrame, groups: AggregateInputs, cohorts: CohortSet
) -> dict[str, dict[str, ColumnComparison]]:
    """Comparison per cohort. Each row is recomputed once."""
    recomputed = _recompute_all(df, groups)
    raters = df[names.RATER_ID].tolist()
    out: dict[str, dict[str, ColumnComparison]] = {}
    for name in COHORT_NAMES:
        members = set(cohorts.members(name))
        out[name] = _compare(df, recomputed, [r in members for r in raters])
    return out