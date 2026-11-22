"""Field_Mapping reader and field classes (R5, design C4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.classes import FIELD_CLASSES
from annotation_autopsy.ingest.study.field_mapping import (
    SOURCE_NULL,
    LinkedTableSpec,
    StudyMappingError,
    apply_missing_code,
    check_columns,
    parse_study_mapping,
    read_study_mapping,
)
from tests.support.study_mapping import make_column, make_mapping, parse_mapping, render_mapping

TABLES = (LinkedTableSpec("extra", "one row per response"),)


def problems_of(columns: list, tables=TABLES) -> str:
    text = render_mapping(make_mapping(columns, tables=tables))
    with pytest.raises(StudyMappingError) as info:
        parse_mapping(text)
    return str(info.value)


def test_valid_mapping_round_trips_through_a_file(tmp_path: Path) -> None:
    mapping = make_mapping(
        [
            make_column("rating"),
            make_column("annotator_race", field_class="research_only"),
            make_column("worker:id", missing_codes=("NA", " na |x"), note="id"),
            make_column("stamp", field_class="linked", target="linked.extra", marker="content_time"),
            make_column("junk", field_class="dropped"),
            make_column("null_col", missing_codes=(SOURCE_NULL,)),
        ],
        tables=TABLES,
    )
    path = tmp_path / "field_mapping.md"
    path.write_bytes(render_mapping(mapping).encode("utf-8"))
    assert read_study_mapping(path) == mapping


def test_field_classes_exclude_derived() -> None:
    assert FIELD_CLASSES == ("shared", "linked", "research_only", "dropped")


def test_derived_columns_rules() -> None:
    fixture = [
        make_column("severity", field_class="linked", target="linked.extra", derived=True),
        make_column("fit", field_class="dropped", derived=True, note="model fit statistic"),
        make_column("rating"),
    ]
    mapping = parse_mapping(render_mapping(make_mapping(fixture, tables=TABLES)))
    assert [c.derived for c in mapping.groups["main"].columns] == [True, True, False]
    # derived true with class shared
    assert "derived and cannot have class shared" in problems_of([make_column("severity", derived=True)])
    # derived true aimed at the label value or a model input
    assert "cannot target 'shared.label_value'" in problems_of(
        [make_column("t", field_class="linked", target="shared.label_value", derived=True)]
    )
    assert "cannot target 'model_input.x'" in problems_of([make_column("s", field_class="shared", target="model_input.x", derived=True)])
    # a missing derived value
    text = render_mapping(make_mapping([make_column("rating")])).replace("| false |", "|  |")
    with pytest.raises(StudyMappingError, match="derived must be 'true' or 'false'"):
        parse_mapping(text)
    # derived is not a Field_Class
    assert "field_class 'derived'" in problems_of([make_column("severity", field_class="derived", target="linked.extra", derived=True)])


def test_unknown_class_and_class_target_mismatch() -> None:
    assert "field_class 'private'" in problems_of([make_column("a", field_class="private")])
    assert "class research_only but target 'shared.a'" in problems_of([make_column("a", field_class="research_only", target="shared.a")])
    assert "malformed target" in problems_of([make_column("a", target="elsewhere")])


def test_dropped_needs_a_reason() -> None:
    column = make_column("a", field_class="dropped")
    column = type(column)(**{**column.__dict__, "note": ""})
    assert "needs a reason" in problems_of([column])


def test_missing_code_note_required() -> None:
    column = make_column("a")
    blank = type(column)(**{**column.__dict__, "missing_code_source": ""})
    assert "no missing_code_source" in problems_of([blank])
    contradiction = type(column)(**{**column.__dict__, "missing_codes": ("NA",)})
    assert "lists missing codes" in problems_of([contradiction])


def test_human_reason_target_needs_a_source_note() -> None:
    assert "needs a note" in problems_of([make_column("why", target="shared.reason")])
    parse_mapping(render_mapping(make_mapping([make_column("why", target="shared.reason", note="paper 3.2 says written by workers")])))


def test_marker_rules_and_linked_table_must_be_listed() -> None:
    assert "can only target linked" in problems_of([make_column("t", marker="content_time")])
    assert "can only target linked" in problems_of([make_column("t", marker="event:submit")])
    assert "not listed" in problems_of([make_column("t", field_class="linked", target="linked.nowhere")])
    assert "marker 'other'" in problems_of([make_column("t", field_class="linked", target="linked.extra", marker="other")])


def test_duplicate_column_and_bad_structure_are_named() -> None:
    assert "listed twice" in problems_of([make_column("a"), make_column("a")])
    for text, message in (
        ("no title\n", "must start with"),
        (render_mapping(make_mapping([make_column("a")])).replace("source_column", "col"), "table header"),
        (render_mapping(make_mapping([make_column("a")])).replace("\n", "\r\n"), "LF"),
    ):
        with pytest.raises(StudyMappingError, match=message):
            parse_study_mapping(text)


def test_errors_list_every_problem_and_no_partial_mapping() -> None:
    message = problems_of([make_column("a", field_class="private"), make_column("b", field_class="dropped", note="x", target="shared.b")])
    assert "'a'" in message and "'b'" in message


def test_check_columns_names_unknown_and_absent_columns() -> None:
    group = make_mapping([make_column("a"), make_column("b")]).groups["main"]
    problems = check_columns(["a", "c"], group)
    assert problems.missing == ("b",)
    assert problems.unexpected == ("c",)
    assert check_columns(["b", "a"], group).ok


def test_apply_missing_code_is_exact() -> None:
    column = make_column("a", missing_codes=("N/A", "-"))
    assert apply_missing_code("N/A", column) is None
    assert apply_missing_code("-", column) is None
    for text in ("n/a", " N/A", "N/A ", "NA", "", "  "):
        assert apply_missing_code(text, column) == text
    null_column = make_column("b", missing_codes=(SOURCE_NULL,))
    assert apply_missing_code(None, null_column) is None
    assert apply_missing_code("null", null_column) == "null"
    with pytest.raises(ValueError):
        apply_missing_code(None, column)


# ---------------------------------------------------------------- Property 8

from dataclasses import replace  # noqa: E402

from hypothesis import given, settings  # noqa: E402
from hypothesis import strategies as st  # noqa: E402

from annotation_autopsy.ingest.study.field_mapping import MappedColumn  # noqa: E402

_WORD = st.text(alphabet="abcdefghij_", min_size=1, max_size=6)
_CELL = st.text(alphabet="abc XYZ:.-é", min_size=1, max_size=8).map(str.strip).filter(bool)
_CODES = st.lists(st.one_of(st.text(alphabet="NA n/a|-\\\"é", max_size=5), st.just(SOURCE_NULL)), max_size=3).map(tuple)


@st.composite
def valid_columns(draw: st.DrawFn, name: str) -> MappedColumn:
    kind = draw(st.sampled_from(["shared", "linked", "research_only", "dropped"]))
    field = draw(_WORD)
    target = {"shared": f"shared.{field}", "linked": "linked.extra", "research_only": "research", "dropped": "dropped"}[kind]
    codes = draw(_CODES)
    return MappedColumn(
        source_column=name,
        internal_name=draw(_CELL),
        field_class=kind,
        target=target,
        derived=draw(st.booleans()) if kind != "shared" else False,
        source_location=draw(_CELL),
        missing_codes=codes,
        missing_code_source=draw(_CELL) if codes else "none documented",
        marker="",
        note=draw(_CELL) if kind == "dropped" else draw(st.one_of(st.just(""), _CELL)),
    )


@st.composite
def valid_mappings(draw: st.DrawFn):
    names = draw(st.lists(_WORD, min_size=1, max_size=5, unique=True))
    columns = [draw(valid_columns(n)) for n in names]
    return make_mapping(columns, tables=TABLES)


def _broken(column: MappedColumn, rule: str) -> MappedColumn:
    if rule == "derived_shared":
        return replace(column, field_class="shared", target="shared.x", derived=True)
    if rule == "derived_label":
        return replace(column, field_class="linked", target="shared.label_value", derived=True)
    if rule == "derived_class":
        return replace(column, field_class="derived")
    if rule == "dropped_no_reason":
        return replace(column, field_class="dropped", target="dropped", note="")
    if rule == "no_code_note":
        return replace(column, missing_code_source="")
    raise AssertionError(rule)


@given(valid_mappings())
@settings(max_examples=60, deadline=None)
def test_property_valid_mapping_round_trips(mapping) -> None:
    """**Validates: Requirements 5.1, 5.2, 5.5, 5.15, 25.15**"""
    assert parse_mapping(render_mapping(mapping)) == mapping


@given(
    valid_mappings(),
    st.sampled_from(["derived_shared", "derived_label", "derived_class", "dropped_no_reason", "no_code_note"]),
    st.data(),
)
@settings(max_examples=80, deadline=None)
def test_property_rule_violation_is_refused(mapping, rule: str, data: st.DataObject) -> None:
    """**Validates: Requirements 5.1, 5.2, 5.5, 5.15, 25.15**"""
    group = mapping.groups["main"]
    index = data.draw(st.integers(0, len(group.columns) - 1))
    columns = list(group.columns)
    columns[index] = _broken(columns[index], rule)
    with pytest.raises(StudyMappingError):
        parse_mapping(render_mapping(make_mapping(columns, tables=TABLES)))
