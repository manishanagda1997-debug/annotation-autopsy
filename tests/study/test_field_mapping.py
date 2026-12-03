"""Field_Mapping reader and field classes (R5, design C4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from annotation_autopsy.ingest.study.classes import FIELD_CLASSES
from annotation_autopsy.ingest.study.field_mapping import (
    GROUP_PREFIX,
    JUDGEMENT_HEADING,
    MODEL_INPUT_COLUMNS,
    MODEL_INPUT_HEADING,
    SOURCE_NULL,
    AllowedCase,
    JudgementList,
    LinkedTableSpec,
    ModelInputDeclaration,
    StudyMappingError,
    apply_missing_code,
    check_columns,
    parse_study_mapping,
    read_study_mapping,
)
from tests.support.study_mapping import (
    judgement_lines,
    make_column,
    make_judgement_list,
    make_mapping,
    parse_mapping,
    render_mapping,
)

TABLES = (LinkedTableSpec("extra", "one row per response"),)

MODEL_INPUT_DECLARATIONS = (
    ModelInputDeclaration("goal", "trajectory.json", "$.goal", None, "non_empty_string", True, "missing_key_is_shortfall"),
    ModelInputDeclaration(
        "actions", "trajectory.json", "$.steps[*].action", "$.steps[*].step", "ordered_action_objects", True,
        "missing_step_or_action_is_shortfall_preserve_source_indices_drop_null_action_properties",
    ),
)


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


def test_model_input_declarations_round_trip_in_the_optional_section() -> None:
    mapping = make_mapping([make_column("rating")], model_input_declarations=MODEL_INPUT_DECLARATIONS)
    text = render_mapping(mapping)

    assert MODEL_INPUT_HEADING in text
    assert tuple(text.split(MODEL_INPUT_HEADING, 1)[1].splitlines()[2].strip("| ").split(" | ")) == MODEL_INPUT_COLUMNS
    assert parse_mapping(text) == mapping


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("trajectory.json", "screenshots.tar", "outside the permitted member set"),
        ("$.steps[*].action", "steps[*].action", "invalid JSON path"),
        ("| true | missing_step_or_action", "| yes | missing_step_or_action", "required must be 'true' or 'false'"),
        ("| true | missing_step_or_action", "| false | missing_step_or_action", "fields must be required"),
        ("missing_step_or_action_is_shortfall_preserve_source_indices_drop_null_action_properties", "shift_actions",
         "missing_handling that does not match its expected_type"),
    ],
)
def test_model_input_declarations_refuse_unpermitted_or_malformed_values(old: str, new: str, message: str) -> None:
    text = render_mapping(make_mapping([make_column("rating")], model_input_declarations=MODEL_INPUT_DECLARATIONS))
    with pytest.raises(StudyMappingError, match=message):
        parse_mapping(text.replace(old, new, 1))


def test_model_input_declarations_refuse_unknown_table_fields_and_duplicate_names() -> None:
    text = render_mapping(make_mapping([make_column("rating")], model_input_declarations=MODEL_INPUT_DECLARATIONS))
    unknown_header = text.replace("| field | source_member |", "| field | extra | source_member |", 1)
    with pytest.raises(StudyMappingError, match="table header"):
        parse_mapping(unknown_header)
    duplicate = text.replace(
        "| actions | trajectory.json | $.steps[*].action | $.steps[*].step | ordered_action_objects | true | "
        "missing_step_or_action_is_shortfall_preserve_source_indices_drop_null_action_properties |",
        "| goal | trajectory.json | $.goal |  | non_empty_string | true | missing_key_is_shortfall |\n"
        "| actions | trajectory.json | $.steps[*].action | $.steps[*].step | ordered_action_objects | true | "
        "missing_step_or_action_is_shortfall_preserve_source_indices_drop_null_action_properties |",
        1,
    )
    with pytest.raises(StudyMappingError, match="field 'goal' appears twice"):
        parse_mapping(duplicate)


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


# ---------------------------------------------------------------- Judgement_List (R5.17, design C4)

ORIGINAL_ID = "shared.original_record_id"


def judgement_columns(*, with_id: bool = True) -> list:
    columns = [
        make_column("item", target="shared.task_id"),
        make_column("annotations[].rater", target="shared.worker_id"),
        make_column("annotations[].choice", target="shared.label_value"),
    ]
    if with_id:
        columns.append(make_column("annotations[].aid", target=ORIGINAL_ID))
    return columns


def judgement_text(columns: list, judgement, *, group_id: str = "main", before: bool = False) -> str:
    """Mapping text with the sub-section after the column table, or before it when ``before`` is set."""
    plain = render_mapping(make_mapping(columns, group_id=group_id))
    block = "\n".join(judgement_lines(judgement)) + "\n"
    if before:
        heading = f"{GROUP_PREFIX}{group_id}\n\n"
        return plain.replace(heading, heading + block, 1)
    return render_mapping(make_mapping(columns, group_id=group_id, judgement_list=judgement))


def judgement_problems(columns: list, judgement, *, group_id: str = "main") -> str:
    """The refusal text; the same text must come back with the sub-section before the column table."""
    messages = []
    for before in (False, True):
        with pytest.raises(StudyMappingError) as info:
            parse_study_mapping(judgement_text(columns, judgement, group_id=group_id, before=before))
        messages.append(str(info.value))
    assert messages[0] == messages[1]
    return messages[0]


def test_judgement_list_declaration_rules() -> None:
    declared = make_judgement_list(element_id_field="aid")
    cases = (AllowedCase("paper table 1", "section 3"), None, AllowedCase("repo readme", "line 4"))
    full = make_judgement_list(
        element_id_field="aid", allow_missing=cases[0], allow_null=cases[1], allow_non_list=cases[2]
    )

    # valid declaration with an element ID field: parsed, equal to the model, both orders, round trip
    mapping = make_mapping(judgement_columns(), judgement_list=full)
    parsed = parse_mapping(render_mapping(mapping))
    assert parsed == mapping
    assert parsed.groups["main"].judgement_list == full
    assert parse_mapping(judgement_text(judgement_columns(), full, before=True)) == mapping
    assert parse_mapping(render_mapping(parsed)) == parsed

    # valid declaration without an element ID field
    derived_ids = make_judgement_list(element_id_field=None)
    mapping = make_mapping(judgement_columns(with_id=False), judgement_list=derived_ids)
    parsed = parse_mapping(render_mapping(mapping))
    assert parsed == mapping
    assert parsed.groups["main"].judgement_list.element_id_field is None
    assert parse_mapping(judgement_text(judgement_columns(with_id=False), derived_ids, before=True)) == mapping

    # every allow_* is None when its cell is empty (fail closed), and the model default is None too
    empty = parsed.groups["main"].judgement_list
    assert (empty.allow_missing, empty.allow_null, empty.allow_non_list) == (None, None, None)
    assert JudgementList("annotations", "item", None).allow_missing is None
    assert parse_mapping(render_mapping(make_mapping(judgement_columns(), judgement_list=full))).groups[
        "main"
    ].judgement_list.allow_null is None

    # a mapping without the sub-section is read exactly as before
    flat = make_mapping([make_column("rating"), make_column("item", target="shared.task_id")])
    assert parse_mapping(render_mapping(flat)) == flat
    assert parse_mapping(render_mapping(flat)).groups["main"].judgement_list is None
    assert JUDGEMENT_HEADING not in render_mapping(flat)
    # a flat group may still name shared.original_record_id: the parser is unchanged, the loader refuses it
    odd = make_mapping([make_column("rid", target=ORIGINAL_ID)])
    assert parse_mapping(render_mapping(odd)) == odd

    # a list field that is also mapped as an ordinary column
    text = judgement_problems([*judgement_columns(), make_column("annotations", field_class="dropped")], declared)
    assert "Group main" in text and "list field 'annotations' is also mapped as an ordinary column" in text

    # a task ID field that is not a mapped parent column with target shared.task_id
    for task_field, columns in (
        ("missing", judgement_columns()),
        ("item", [make_column("item", target="shared.task_type"), *judgement_columns()[1:]]),
        ("annotations[].rater", judgement_columns()),
        ("", judgement_columns()),
    ):
        text = judgement_problems(columns, make_judgement_list(task_id_field=task_field, element_id_field="aid"))
        assert f"task_id_field {task_field!r} is not a mapped parent column with target shared.task_id" in text

    # an element_id_field that is not a mapped element column with target shared.original_record_id
    text = judgement_problems(judgement_columns(), make_judgement_list(element_id_field="nope"))
    assert "element_id_field 'nope' is not a mapped element column with target shared.original_record_id" in text
    wrong_target = [*judgement_columns(with_id=False), make_column("annotations[].aid", target="shared.label_type")]
    assert "element_id_field 'aid' is not a mapped element column" in judgement_problems(wrong_target, declared)
    parent_only = [*judgement_columns(with_id=False), make_column("aid", target=ORIGINAL_ID)]
    text = judgement_problems(parent_only, declared)
    assert "element_id_field 'aid' is not a mapped element column" in text
    assert "column 'aid' cannot target shared.original_record_id" in text

    # a declaration without element_id_field refuses a column that targets shared.original_record_id
    text = judgement_problems(judgement_columns(), derived_ids)
    assert "column 'annotations[].aid' cannot target shared.original_record_id" in text

    # shared.original_record_id on a non-ID column is refused, even next to a valid ID column
    for other in (
        make_column("annotations[].choice2", target=ORIGINAL_ID),
        make_column("parent_id", target=ORIGINAL_ID),
    ):
        text = judgement_problems([*judgement_columns(), other], declared)
        assert f"column {other.source_column!r} cannot target shared.original_record_id" in text
        assert "annotations[].aid" not in text

    # an element column of class research_only without a worker ID element column
    research = make_column("annotations[].age", field_class="research_only")
    no_worker = [c for c in judgement_columns() if c.source_column != "annotations[].rater"]
    text = judgement_problems([*no_worker, research], declared)
    assert "element column 'annotations[].age' is research_only but no element column has target shared.worker_id" in text
    parse_mapping(judgement_text([*judgement_columns(), research], declared))  # worker ID element column present: accepted
    parent_worker = [*no_worker, make_column("worker", target="shared.worker_id"), research]
    assert "research_only" in judgement_problems(parent_worker, declared)  # a parent-level worker ID does not count

    # a Judgement_List in a model-evaluation group
    assert "model-evaluation group cannot declare a Judgement list" in judgement_problems(
        judgement_columns(), declared, group_id="model_evaluation"
    )
    model_column = make_column("score", field_class="linked", target="model_eval.score")
    assert "model-evaluation group" in judgement_problems([*judgement_columns(), model_column], declared)

    # in a declaring group, an element column of another list field is refused
    other_list = [*judgement_columns(), make_column("other[].x", target="shared.human_response")]
    text = judgement_problems(other_list, declared)
    assert "element column 'other[].x' names a list field that is not declared" in text

    # a group without the sub-section: "a[].b" is an ordinary column, read as before
    ordinary = make_column("a[].b", target="shared.human_response")
    plain = parse_mapping(render_mapping(make_mapping([ordinary, make_column("item", target="shared.task_id")])))
    assert plain.groups["main"].columns[0] == ordinary
    assert plain.groups["main"].judgement_list is None

    # an allow_* entry that is filled but incomplete; the message names the group and key, not the cell text
    for key in ("allow_missing", "allow_null", "allow_non_list"):
        for incomplete in (AllowedCase("SRC-TEXT", ""), AllowedCase("", "LOC-TEXT")):
            text = judgement_problems(judgement_columns(), make_judgement_list(element_id_field="aid", **{key: incomplete}))
            assert f"Group main: {key} is filled but incomplete" in text
            assert "SRC-TEXT" not in text and "LOC-TEXT" not in text

    # sub-section shape: unknown key, missing key, duplicate heading
    text = judgement_text(judgement_columns(), declared)
    with pytest.raises(StudyMappingError, match="unknown key 'extra'"):
        parse_study_mapping(text.replace("| allow_null |", "| extra |"))
    with pytest.raises(StudyMappingError, match="no row for key 'allow_null'"):
        parse_study_mapping(text.replace("| allow_null |  |  |  |\n", ""))
    with pytest.raises(StudyMappingError, match="appears twice"):
        parse_study_mapping(text.replace(JUDGEMENT_HEADING, JUDGEMENT_HEADING + "\n\n" + JUDGEMENT_HEADING, 1))
