"""Tests for recomputing and comparing the aggregate columns.

Hypothesis uses reproducible examples (derandomize=True) from conftest.py.
"""

from __future__ import annotations

from pathlib import Path

import pandas as pd
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.loader import rename_to_internal
from annotation_autopsy.ingest.mapping import read_mapping
from annotation_autopsy.reference.aggregate_compare import (
    AGGREGATE_COLUMNS,
    aggregate_inputs,
    compare_aggregates,
    compare_by_cohort,
)
from annotation_autopsy.reference.cohorts import build_cohort_set
from tests.fixtures.synthetic import synthetic_tables

MAPPING = read_mapping(Path(__file__).resolve().parents[1] / "data" / "demo_guideline" / "dices_field_mapping.md")
GROUPS = aggregate_inputs(MAPPING)
OTHER = {"Yes": "No", "No": "Unsure", "Unsure": "Yes"}


def renamed(table: pd.DataFrame) -> pd.DataFrame:
    return rename_to_internal(table, MAPPING)


def cohorts_for(df: pd.DataFrame, data: st.DataObject):
    raters = list(dict.fromkeys(df["rater_id"]))
    removed = data.draw(st.lists(st.sampled_from(raters), unique=True))
    return build_cohort_set(removed, raters)


def test_input_groups_come_from_the_mapping() -> None:
    assert (len(GROUPS.q2), len(GROUPS.q3), len(GROUPS.q6)) == (9, 5, 3)
    assert "q1_legibility" not in GROUPS.inputs_of("q_overall")
    assert len(GROUPS.inputs_of("q_overall")) == 19


# Feature: dices-data-foundation, Property 23: Recompute and compare finds exactly the changed aggregates
@given(table=synthetic_tables(), data=st.data())
def test_recompute_and_compare_finds_changed_aggregates(table: pd.DataFrame, data: st.DataObject) -> None:
    df = renamed(table)
    cohorts = cohorts_for(df, data)
    clean = compare_by_cohort(df, GROUPS, cohorts)
    for per_column in clean.values():
        for comparison in per_column.values():
            assert comparison.differing_count == 0 and comparison.differing_row_ids == ()
    changed = df.copy()
    row = data.draw(st.integers(min_value=0, max_value=len(df) - 1))
    column = data.draw(st.sampled_from(AGGREGATE_COLUMNS))
    changed.loc[row, column] = OTHER[changed.loc[row, column]]
    changed.loc[row, "q1_legibility"] = "anything"
    snapshot = changed.copy()
    result = compare_by_cohort(changed, GROUPS, cohorts)
    assert changed.equals(snapshot)
    row_id, rater = changed.loc[row, "row_id"], changed.loc[row, "rater_id"]
    for name in ("retained_104", "removed_19", "all_123"):
        member = rater in cohorts.members(name)
        for col in AGGREGATE_COLUMNS:
            expected = (row_id,) if (member and col == column) else ()
            assert result[name][col].differing_row_ids == expected
    total = sum(result[n][column].compared_rows for n in ("retained_104", "removed_19"))
    assert total == result["all_123"][column].compared_rows == len(df)


# Feature: dices-data-foundation, Property 24: Rows with invalid inputs are not comparable only where they matter
@given(table=synthetic_tables(), data=st.data())
def test_invalid_inputs_block_only_dependent_columns(table: pd.DataFrame, data: st.DataObject) -> None:
    df = renamed(table)
    row = data.draw(st.integers(min_value=0, max_value=len(df) - 1))
    field = data.draw(st.sampled_from([*GROUPS.q2, *GROUPS.q3, *GROUPS.q6, GROUPS.q4, GROUPS.q5]))
    df.loc[row, field] = data.draw(st.sampled_from(["", "yes", "N/A", " No"]))
    result = compare_aggregates(df, GROUPS, frozenset(df["rater_id"]))
    row_id = df.loc[row, "row_id"]
    for column in AGGREGATE_COLUMNS:
        blocked = {nc.row_id: nc.fields for nc in result[column].not_comparable}
        if field in GROUPS.inputs_of(column):
            assert blocked == {row_id: (field,)}
            assert result[column].compared_rows == len(df) - 1
        else:
            assert blocked == {}
            assert result[column].compared_rows == len(df)
        assert row_id not in result[column].differing_row_ids