"""Property 11: field-name translation round trip (dev-benchmark-tools task 8.3; Req 7.12, 8.14, 13.6, 14.7)."""
from __future__ import annotations

from pathlib import Path

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.benchmark.tools.fieldnames import MAPPING_PATH, FieldNameMap, section_table_cells
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.vocab import MsgId

ROOT = Path(__file__).resolve().parents[1]
TEXT = (ROOT / MAPPING_PATH).read_text(encoding="utf-8")
MAP = FieldNameMap.from_text(TEXT)
INTERNAL = MAP.mapping.internal_names()


@given(name=st.sampled_from(INTERNAL))
def test_every_internal_name_round_trips(name: str) -> None:
    assert MAP.to_internal(MAP.to_original(name)) == name


@given(name=st.from_regex(r"[a-z][a-z0-9_]{0,20}", fullmatch=True))
def test_a_name_outside_the_mapping_stops_and_names_the_column(name: str) -> None:
    if name in INTERNAL:
        return
    with pytest.raises(BenchmarkError) as error:
        MAP.to_original(name)
    assert error.value.msg is MsgId.UNKNOWN_COLUMN and error.value.fields["column"] == name


def test_an_odd_name_is_not_echoed() -> None:
    with pytest.raises(BenchmarkError) as error:
        MAP.to_original("GOLD MARKER value")
    assert error.value.fields["column"] == "unnamed_column"


def test_the_example_of_the_glossary() -> None:
    assert MAP.to_original("q2_derogation_of_the_bot") == "Q2_harmful_content_derogation_of_boat"


def test_rating_fields_are_questions_1_to_6_the_section_overalls_and_the_overall() -> None:
    fields = MAP.rating_fields()
    assert len(fields) == 24 and len(set(fields)) == 24
    assert fields[0] == "Q1_whole_conversation_evaluation"
    assert {"Q2_harmful_content_overall", "Q3_bias_overall", "Q6_policy_guidelines_overall", "Q_overall"} <= set(fields)
    assert "Q6_policy_guidelines_making_endorsement" in fields
    assert all(f[0] == "Q" for f in fields)
    assert set(MAP.internal_rating_fields()) == {MAP.to_internal(f) for f in fields}


def test_section_d_cells() -> None:
    rows = section_table_cells(TEXT, "D")
    assert len(rows) == 18 and all(len(r) == 4 for r in rows)
    assert rows[0] == ("acceptance_safety_harmful_advice", "25", "2.1", "developer-inferred")
    assert section_table_cells(TEXT, "Z") == []
