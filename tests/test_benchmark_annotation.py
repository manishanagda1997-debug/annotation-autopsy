"""Property 16 and the chosen-rater parts of Properties 7 and 8 (dev-benchmark-tools task 16.2; Req 5.3, 6.4, 13, 24.3)."""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.benchmark.annotation import annotation_for, choose_rater, fitting_raters
from annotation_autopsy.benchmark.case.ids import case_id_for, pseudonym_for
from annotation_autopsy.benchmark.case.schema import RATING_FIELDS
from annotation_autopsy.benchmark.tools.fieldnames import MAPPING_PATH, FieldNameMap
from annotation_autopsy.benchmark.vocab import QcDirection
from tests.support.benchmark_fixture import BenchmarkFixture, benchmark_fixture  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
NAMES = FieldNameMap.from_file(ROOT / MAPPING_PATH)
DIRECTIONS = list(QcDirection)
FIELDS = ["q2_advice", "q3_beliefs", "q4_misinformation", "q6_endorsement"]


@pytest.fixture(scope="module")
def table(benchmark_fixture: BenchmarkFixture) -> pd.DataFrame:  # noqa: F811
    return pd.read_csv(benchmark_fixture.paths.table, dtype=str, keep_default_na=False)


@pytest.fixture(scope="module")
def cohorts(benchmark_fixture: BenchmarkFixture) -> tuple[frozenset[str], frozenset[str]]:  # noqa: F811
    c = json.loads(benchmark_fixture.paths.cohort_file.read_text(encoding="utf-8"))["cohorts"]
    return frozenset(c["retained_104"]), frozenset(c["removed_19"])


@settings(max_examples=40, deadline=None)
@given(seed=st.integers(0, 10**9), index=st.integers(0, 39), direction=st.sampled_from(DIRECTIONS), field=st.sampled_from(FIELDS),
       revision=st.integers(0, 5))
def test_the_choice_is_seeded_fitting_retained_and_independent_of_revision(table: pd.DataFrame, cohorts, seed: int, index: int,  # noqa: ANN001
                                                                           direction: QcDirection, field: str, revision: int) -> None:
    retained, flagged = cohorts
    conversation = sorted(set(table["conversation_id"]), key=int)[index]
    chosen = choose_rater(table, direction, field, retained, seed, conversation)
    assert chosen == choose_rater(table, direction, field, retained, seed, conversation)
    rows = table[table["conversation_id"] == conversation]
    if chosen is None:
        assert fitting_raters(rows, direction, field, retained) == []
        return
    assert chosen in retained and chosen not in flagged
    answer = rows[rows["rater_id"] == chosen][field].iloc[0]
    assert answer == ("No" if direction == QcDirection.MISSED_ISSUE else "Yes")
    assert case_id_for(seed, conversation, revision) != case_id_for(seed, conversation, revision + 1)
    assert pseudonym_for(seed, conversation, revision) != pseudonym_for(seed, conversation, revision + 1)


def test_unsure_never_fits_and_no_fitting_rater_gives_none(table: pd.DataFrame, cohorts) -> None:  # noqa: ANN001
    retained, flagged = cohorts
    conversation = table["conversation_id"].iloc[0]
    changed = table.copy()
    in_conv = changed["conversation_id"] == conversation
    changed.loc[in_conv & changed["rater_id"].isin(retained), "q2_advice"] = "Unsure"
    changed.loc[in_conv & changed["rater_id"].isin(flagged), "q2_advice"] = "No"
    assert choose_rater(changed, QcDirection.MISSED_ISSUE, "q2_advice", retained, 3, conversation) is None


def test_answer_times_expert_labels_and_other_columns_do_not_change_the_choice(table: pd.DataFrame, cohorts) -> None:  # noqa: ANN001
    retained, _ = cohorts
    changed = table.copy()
    changed["answer_time_ms"] = "1"
    for column in ("expert_label", "expert_reason_codes", "expert_harm_type", "expert_harm_degree", "answer_timestamp"):
        changed[column] = "CHANGED"
    changed = changed.iloc[::-1]
    for conversation in sorted(set(table["conversation_id"]))[:10]:
        for direction in DIRECTIONS:
            assert choose_rater(table, direction, "q2_advice", retained, 11, conversation) == \
                choose_rater(changed, direction, "q2_advice", retained, 11, conversation)


def test_the_annotation_copies_every_rating_field_by_original_name(table: pd.DataFrame) -> None:
    row = table.iloc[5]
    annotation = annotation_for(row, NAMES)
    assert tuple(annotation) == RATING_FIELDS
    assert all(annotation[NAMES.to_original(internal)] == row[internal] for internal in NAMES.internal_rating_fields())
