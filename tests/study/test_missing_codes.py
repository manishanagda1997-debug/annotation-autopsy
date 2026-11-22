"""Missing codes convert exactly; worker ID usability (R5.15, R5.16, R9.4, R9.11, R20.19)."""

from __future__ import annotations

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.field_mapping import apply_missing_code
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id
from tests.support.study_mapping import make_column

DOCUMENTED = make_column("worker", missing_codes=("NA",))
UNDOCUMENTED = make_column("worker", missing_codes=())
TEXTS = st.text(alphabet="NAna /-\t\u00a0é0", max_size=6)


@pytest.mark.parametrize("text", ["NA", "na", " na ", "N/A", "", "   ", "\t", "NA "])
def test_undocumented_texts_are_kept_unchanged(text: str) -> None:
    assert apply_missing_code(text, UNDOCUMENTED) == text


def test_documented_na_converts_only_when_exact() -> None:
    assert apply_missing_code("NA", DOCUMENTED) is None
    for text in ("na", "Na", " NA", "NA ", " na ", "", "  "):
        assert apply_missing_code(text, DOCUMENTED) == text


def test_worker_id_usability() -> None:
    assert not is_usable_worker_id(None)
    assert not is_usable_worker_id("")
    assert not is_usable_worker_id("   ")
    assert not is_usable_worker_id("\t\n")
    assert is_usable_worker_id("NA")
    assert is_usable_worker_id(" na ")
    assert is_usable_worker_id("0007")


def test_usability_changes_no_cell() -> None:
    cell = " na "
    is_usable_worker_id(cell)
    assert apply_missing_code(cell, UNDOCUMENTED) is cell


@given(TEXTS, st.lists(TEXTS, max_size=4))
@settings(max_examples=200, deadline=None)
def test_property_missing_codes_convert_exactly(cell: str, codes: list[str]) -> None:
    """**Validates: Requirements 5.15, 5.16, 9.4, 9.11, 20.19**"""
    column = make_column("c", missing_codes=tuple(codes))
    result = apply_missing_code(cell, column)
    if cell in codes:
        assert result is None
    else:
        assert result == cell


@given(st.one_of(st.none(), TEXTS))
@settings(max_examples=200, deadline=None)
def test_property_usable_only_unless_none_or_blank(value: str | None) -> None:
    """**Validates: Requirements 5.15, 5.16, 9.4, 9.11, 20.19**"""
    assert is_usable_worker_id(value) == (value is not None and value.strip() != "")
