"""Missing codes convert exactly; worker ID usability (R5.15, R5.16, R9.4, R9.11, R20.19)."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.field_mapping import GroupMapping, LinkedTableSpec, StudyMapping, apply_missing_code
from annotation_autopsy.ingest.study.tables import read_shared_table, read_table
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id
from tests.support.study_loader_env import FileSpec, build_env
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


# Invented text. The empty text is a documented code of "majority_bucket" only (R5.19).
CODE_SOURCE = (
    "rater,item,majority_bucket,note,label\n"
    "w1,t1,high,,yes\n"  # "" in another column, bucket filled
    "w1,t2,,,no\n"  # "" in the declared column and in another column, same row
    "w2,t3,,said x,yes\n"  # "" in the declared column, another row
    "w2,t4,low,fine,\n"  # "" in a third column, another row
    "w3,t5, ,,no\n"  # a single space is not the documented code
    "w3,t6,NA,y,no\n"  # "NA" is not documented either
)


def _code_env(root: Path):  # type: ignore[no-untyped-def]
    columns = [
        make_column("rater", target="shared.worker_id"),
        make_column("item", target="shared.task_id"),
        make_column("majority_bucket", field_class="linked", target="linked.extra", missing_codes=("",)),
        make_column("note", target="shared.human_response"),
        make_column("label", target="shared.label_value"),
    ]
    mapping = StudyMapping("toy", {"main": GroupMapping("main", tuple(columns))}, {"extra": LinkedTableSpec("extra", "record")})
    return build_env(root, mapping=mapping, files=[FileSpec("data/codes.csv", "main", CODE_SOURCE)], timing=[])


def test_missing_code_applies_to_declared_column_only(tmp_path: Path) -> None:
    """R5.19: the code of one column is not applied to the same text in other columns."""
    env = _code_env(tmp_path)
    raw = env.paths.raw_dir("toy") / "data" / "codes.csv"
    before = raw.read_bytes()
    source = list(csv.DictReader(io.StringIO(CODE_SOURCE, newline="")))
    summary = env.load(output_dir=tmp_path / "out")
    assert raw.read_bytes() == before  # the Raw_File is unchanged by the load

    # cells of the declared column whose text equals the code exactly, counted in the source text
    expected = sum(1 for row in source if row["majority_bucket"] == "")
    assert expected == 2
    columns, rows = read_table(summary.output_dir / "linked_extra.csv")
    bucket = [dict(zip(columns, row, strict=True))["majority_bucket"] for row in rows]
    assert bucket.count(None) == expected
    assert bucket == [None if row["majority_bucket"] == "" else row["majority_bucket"] for row in source]
    assert bucket[4] == " " and bucket[5] == "NA"  # near variants and an undocumented "NA" stay unchanged

    # the same "" in other columns is stored unchanged, never as a Missing_Value
    shared_columns, shared_rows = read_shared_table(summary.output_dir / "shared_table.csv")
    shared = [dict(zip(shared_columns, row, strict=True)) for row in shared_rows]
    assert [r["human_response"] for r in shared] == [row["note"] for row in source]
    assert [r["label_value"] for r in shared] == [row["label"] for row in source]
    assert sum(1 for row in source if row["note"] == "") == 3 and sum(1 for row in source if row["label"] == "") == 1
    assert all(r["human_response"] is not None and r["label_value"] is not None for r in shared)
    assert [r["task_id"] for r in shared] == [row["item"] for row in source]
