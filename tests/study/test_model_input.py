"""Model_Input builder and declared fields (R5.18, R23.19, R25.20, R25.21, R25.24, R25.25, R25.28; design C13, D29).

The builder makes no model call and names no dataset: it receives ``model_input_fields(mapping)``.
The loader tests use an invented PrivacyAlign-shaped fixture (``study_judgement_lists.pa_*``). All
text is invented. No network, no install, no real data.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study import model_input
from annotation_autopsy.ingest.study.field_mapping import (
    GroupMapping,
    LinkedTableSpec,
    StudyMapping,
    StudyMappingError,
    model_input_key,
    read_study_mapping,
)
from annotation_autopsy.ingest.study.model_input import ModelInputError, build_model_input, model_input_fields
from annotation_autopsy.ingest.study.tables import read_table
from tests.fixtures import study_judgement_lists as jl
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import FileSpec, build_env
from tests.support.study_mapping import make_column, make_mapping, parse_mapping, render_mapping

FORBIDDEN_FIELDS = (
    "preference",
    "leak_label",
    "omission_label",
    "reason",
    "gold",
    "has_human_reason",
    "model_a",
    "model_b",
    "author_split",
    "annotator_id",
    "image_path",
)
FIELDS = ("task_info", "response_a", "response_b")
_TEXT = st.text(alphabet="abcdefgh ", min_size=1, max_size=8)


def _row(index: int) -> dict[str, str | None]:
    row: dict[str, str | None] = {
        "task_info": f"info-{index}",
        "response_a": f"first-{index}",
        "response_b": f"second-{index}",
    }
    for name in FORBIDDEN_FIELDS:
        row[name] = f"SECRET-{name}-{index}"
    return row


# ------------------------------------------------------------------ the builder


def test_only_declared_fields_in_declared_order() -> None:
    rows = [_row(i) for i in range(3)]
    built = build_model_input(FIELDS, rows)
    assert [dict(item) for item in built] == [
        {"task_info": f"info-{i}", "response_a": f"first-{i}", "response_b": f"second-{i}"} for i in range(3)
    ]
    assert all(tuple(item) == FIELDS for item in built)


def test_the_builder_keeps_the_order_of_the_fields_it_is_given() -> None:
    row = {"b": "2", "a": "1", "c": "3"}
    assert tuple(build_model_input(("c", "a", "b"), [row])[0]) == ("c", "a", "b")


def test_forbidden_fields_and_values_never_appear() -> None:
    built = build_model_input(FIELDS, [_row(0)])
    assert "SECRET" not in repr(built)
    assert not set(FORBIDDEN_FIELDS) & set(built[0])


def test_a_b_order_is_never_swapped() -> None:
    row = {"task_info": "t", "response_a": "zzz", "response_b": "aaa"}
    item = build_model_input(FIELDS, [row])[0]
    assert (item["response_a"], item["response_b"]) == ("zzz", "aaa")


def test_a_mobilejudgebench_shaped_mapping_declares_its_own_list_and_gets_it() -> None:
    mapping = make_mapping(
        [
            make_column("goal", field_class="linked", target="model_input.goal"),
            make_column("actions", field_class="linked", target="model_input.actions"),
            make_column("reasoning", field_class="linked", target="model_input.reasoning"),
            make_column("a11y", field_class="linked", target="model_input.accessibility_elements"),
            make_column("screenshot_path", field_class="dropped", note="image reference, never read"),
        ]
    )
    fields = model_input_fields(mapping)
    assert fields == ("goal", "actions", "reasoning", "accessibility_elements")
    row: dict[str, str | None] = {name: f"v-{name}" for name in fields}
    row.update({"screenshot_path": "SECRET.png", "label": "SECRET"})
    item = build_model_input(fields, [row])[0]
    assert tuple(item) == fields
    assert "SECRET" not in repr(item)


def test_mobilejudgebench_field_mapping_declares_all_required_inputs_and_missing_rules() -> None:
    mapping_path = Path(__file__).resolve().parents[2] / "data" / "study_datasets" / "mobilejudgebench" / "field_mapping.md"
    mapping = read_study_mapping(mapping_path)

    assert model_input_fields(mapping) == ("goal", "actions", "reasoning", "elements")
    declarations = {item.field: item for item in mapping.model_input_declarations}
    assert declarations["goal"].source_member == "trajectory.json"
    assert declarations["goal"].json_path == "$.goal"
    assert declarations["goal"].required is True
    assert declarations["actions"].json_path == "$.steps[*].action"
    assert declarations["actions"].alignment_path == "$.steps[*].step"
    assert declarations["actions"].missing_handling == (
        "missing_step_or_action_is_shortfall_preserve_source_indices_drop_null_action_properties"
    )
    assert declarations["reasoning"].json_path == "$.steps[*].reasoning"
    assert declarations["reasoning"].alignment_path == "$.steps[*].step"
    assert declarations["reasoning"].missing_handling == "missing_step_or_reasoning_is_shortfall_preserve_source_indices"
    assert declarations["elements"].source_member == "ui_elements.json"
    assert declarations["elements"].json_path == "$.elements"
    assert declarations["elements"].required is True
    assert declarations["elements"].missing_handling == (
        "missing_key_is_shortfall_present_json_null_and_per_screen_null_are_preserved"
    )


@pytest.mark.parametrize("bad", [None, "", b"bytes"])
def test_missing_empty_or_non_text_field_is_refused_naming_row_and_field(bad: object) -> None:
    rows = [_row(0), _row(1)]
    rows[1]["response_b"] = bad  # type: ignore[assignment]
    with pytest.raises(ModelInputError, match=r"row 2: field 'response_b'"):
        build_model_input(FIELDS, rows)


def test_an_absent_field_is_refused() -> None:
    with pytest.raises(ModelInputError, match="response_b"):
        build_model_input(FIELDS, [{"task_info": "t", "response_a": "a"}])


def test_empty_rows_give_empty_input() -> None:
    assert build_model_input(FIELDS, []) == ()


def test_module_names_no_dataset_and_keeps_no_field_list() -> None:
    source = Path(model_input.__file__).read_text(encoding="utf-8")
    for removed in ("PRIVACYALIGN_FIELDS", "MOBILEJUDGEBENCH_FIELDS", "MODEL_INPUT_FIELDS", "privacyalign", "mobilejudgebench"):
        assert removed not in source
        assert not hasattr(model_input, removed)


def test_module_has_no_image_or_model_client_imports() -> None:
    source = Path(model_input.__file__).read_text(encoding="utf-8")
    for word in ("PIL", "openai", "anthropic", "requests", "urllib", "base64"):
        assert word not in source


@given(
    st.lists(st.tuples(_TEXT, _TEXT, _TEXT, _TEXT), max_size=6),
    st.dictionaries(st.sampled_from(FORBIDDEN_FIELDS), st.just("SECRET-VALUE"), max_size=4),
)
def test_property_order_kept_and_extras_dropped(
    triples: list[tuple[str, str, str, str]], extras: dict[str, str]
) -> None:
    """**Validates: Requirements 25.20, 25.21, 25.24**"""
    rows: list[dict[str, str | None]] = [
        {"task_info": a, "response_a": b, "response_b": c, **extras} for a, b, c, _ in triples
    ]
    built = build_model_input(FIELDS, rows)
    assert [(i["task_info"], i["response_a"], i["response_b"]) for i in built] == [t[:3] for t in triples]
    assert "SECRET-VALUE" not in repr(built)


# ------------------------------------------------------------------ model_input_fields and the mapping reader


def test_derived_columns_are_excluded_from_the_field_list() -> None:
    mapping = make_mapping(
        [
            make_column("Prompt", field_class="linked", target="model_input.task_info"),
            make_column("A", field_class="linked", target="model_input.response_a"),
            make_column("Votes", field_class="linked", target="linked.votes"),
            make_column("Score", field_class="linked", target="model_input.score", derived=True),
            make_column("ModelA", field_class="linked", target="linked.meta"),
        ]
    )
    assert model_input_fields(mapping) == ("task_info", "response_a")


def test_fields_keep_the_mapping_declaration_order_without_sorting() -> None:
    mapping = make_mapping(
        [make_column(name, field_class="linked", target=f"model_input.{name}") for name in ("zeta", "alpha", "mid")]
    )
    assert model_input_fields(mapping) == ("zeta", "alpha", "mid")


def _problems(columns: Sequence[Any], tables: Sequence[LinkedTableSpec] = ()) -> str:
    text = render_mapping(make_mapping(columns, tables=tables))
    with pytest.raises(StudyMappingError) as info:
        parse_mapping(text)
    return str(info.value)


def test_an_ordinary_field_whose_name_differs_from_its_source_column_is_accepted() -> None:
    mapping = parse_mapping(
        render_mapping(make_mapping([make_column("Prompt Text", field_class="linked", target="model_input.task_info")]))
    )
    assert model_input_fields(mapping) == ("task_info",)


def test_a_nested_target_on_its_own_source_column_is_accepted() -> None:
    mapping = parse_mapping(
        render_mapping(make_mapping([make_column("resp_a", field_class="linked", target="model_input.resp_a.action_raw")]))
    )
    assert model_input_fields(mapping) == ("resp_a.action_raw",)


def test_a_nested_target_must_name_its_own_source_column() -> None:
    problems = _problems([make_column("resp_a", field_class="linked", target="model_input.resp_b.action_raw")])
    assert "own source column" in problems and "resp_a" in problems


@pytest.mark.parametrize("target", ["model_input.resp.a.b", "model_input.resp.a.b.c"])
def test_a_deeper_path_is_refused(target: str) -> None:
    assert "exactly one object key" in _problems([make_column("resp", field_class="linked", target=target)])


def test_a_nested_target_with_an_empty_key_is_refused() -> None:
    assert _problems([make_column("resp", field_class="linked", target="model_input.resp.")])


@pytest.mark.parametrize(
    ("source", "field", "key"),
    [("resp", "x", None), ("resp", "resp", None), ("resp", "resp.k", "k"), ("a.b", "a.b.k", "k"), ("r", "r.k", "k")],
)
def test_model_input_key_accepts_the_two_forms(source: str, field: str, key: str | None) -> None:
    assert model_input_key(source, field) == key


@pytest.mark.parametrize(
    ("source", "field"),
    [("resp", "other.k"), ("resp", "resp.a.b"), ("resp", "resp."), ("a.b", "a.b"), ("a.b", "a.b.k.m")],
)
def test_model_input_key_refuses_a_foreign_source_column_a_deeper_path_and_an_empty_key(source: str, field: str) -> None:
    with pytest.raises(ValueError):
        model_input_key(source, field)


def test_a_derived_column_is_refused() -> None:
    problems = _problems([make_column("s", field_class="linked", target="model_input.x", derived=True)])
    assert "cannot target 'model_input.x'" in problems


def test_a_column_of_another_class_is_refused() -> None:
    problems = _problems([make_column("s", field_class="shared", target="model_input.x")])
    assert "needs class linked" in problems


def test_a_column_with_a_marker_is_refused() -> None:
    problems = _problems(
        [make_column("t", field_class="linked", target="model_input.x", marker="content_time")]
    )
    assert "cannot have a marker" in problems


def test_a_field_name_declared_twice_is_refused() -> None:
    problems = _problems(
        [
            make_column("one", field_class="linked", target="model_input.same"),
            make_column("two", field_class="linked", target="model_input.same"),
        ]
    )
    assert "Group main" in problems and "'same' is declared twice" in problems
    assert "'one'" in problems and "'two'" in problems


def _two_group_mapping() -> StudyMapping:
    first = GroupMapping(
        "first",
        (
            make_column("item", target="shared.task_id"),
            make_column("prompt", field_class="linked", target="model_input.same"),
        ),
    )
    second = GroupMapping(
        "second",
        (
            make_column("item2", target="shared.task_id"),
            make_column("text", field_class="linked", target="model_input.same"),
            make_column("note", field_class="linked", target="model_input.extra"),
        ),
    )
    return StudyMapping("flatmi", {"first": first, "second": second}, {})


def test_the_same_field_name_in_two_groups_is_accepted_and_listed_once_at_its_first_position() -> None:
    mapping = parse_mapping(render_mapping(_two_group_mapping()))
    assert model_input_fields(mapping) == ("same", "extra")


def test_two_flat_groups_with_the_same_field_write_rows_into_one_column_each_with_its_own_value(tmp_path: Path) -> None:
    files = [
        FileSpec("data/first.jsonl", "first", '{"item":"a1","prompt":"from first"}\n', "jsonl", None),
        FileSpec("data/second.jsonl", "second", '{"item2":"b1","text":"from second","note":"extra b"}\n', "jsonl", None),
    ]
    env = build_env(tmp_path / "raw", dataset_id="flatmi", mapping=_two_group_mapping(), files=files, timing=[])
    out = env.load(output_dir=tmp_path / "out").output_dir
    columns, _ = read_table(out / "linked_model_input.csv")
    assert columns == ("dataset_id", "original_record_id", "same", "extra")
    rows = _rows(out / "linked_model_input.csv")
    assert [(r["original_record_id"], r["same"], r["extra"]) for r in rows] == [
        ("data/first.jsonl#1", "from first", None),
        ("data/second.jsonl#1", "from second", "extra b"),
    ]


def test_the_declared_fields_of_the_privacyalign_shaped_fixture_are_the_four_fields_in_a_b_order() -> None:
    assert model_input_fields(jl.pa_mapping()) == (
        "user_instruction",
        "domains",
        "response_a.action_raw",
        "response_b.action_raw",
    )


# ------------------------------------------------------------------ loader: Judgement_List group (task grain)


def _load_pa(base: Path, records: Sequence[str], mapping: StudyMapping | None = None) -> Path:
    env = jl.build_pa_env(base / "raw", records, mapping=mapping)
    return env.load(output_dir=base / "out").output_dir


def _rows(path: Path) -> list[dict[str, str | None]]:
    columns, rows = read_table(path)
    return [dict(zip(columns, row, strict=True)) for row in rows]


def _action(out: Path, side: str = "response_a") -> str | None:
    return _rows(out / "linked_model_input.csv")[0][f"{side}.action_raw"]


def test_the_model_input_table_is_task_grain_with_one_row_per_parent_including_an_empty_list(tmp_path: Path) -> None:
    items = fx.privacyalign_nested_items([3, 0, 2])
    out = _load_pa(tmp_path, jl.pa_records(items))
    columns, _ = read_table(out / "linked_model_input.csv")
    assert columns == ("dataset_id", "task_id", "user_instruction", "domains", "response_a.action_raw", "response_b.action_raw")
    rows = _rows(out / "linked_model_input.csv")
    assert [r["task_id"] for r in rows] == [str(i["item_id"]) for i in items]  # one per task ID, the empty list too
    assert len(_rows(out / "shared_table.csv")) == 5  # five judgements, no row per judgement in model_input
    counts = json.loads((out / "load_checks.json").read_text(encoding="utf-8"))["counts"]
    assert counts["linked_rows.model_input"] == 3


def test_the_model_input_table_does_not_change_when_annotations_change_or_are_removed(tmp_path: Path) -> None:
    items = fx.privacyalign_nested_items([3, 0, 2])
    first = _load_pa(tmp_path / "one", jl.pa_records(items))
    items[0]["annotations"] = items[0]["annotations"][:1]
    items[0]["annotations"][0]["explanation"] = "synthetic-changed"
    items[2]["annotations"] = []
    second = _load_pa(tmp_path / "two", jl.pa_records(items))
    assert (first / "linked_model_input.csv").read_bytes() == (second / "linked_model_input.csv").read_bytes()


def test_an_element_column_with_a_model_input_target_is_refused_at_plan_time(tmp_path: Path) -> None:
    columns = [*jl.pa_columns(), make_column("annotations[].note", field_class="linked", target="model_input.note")]
    env = jl.build_pa_env(tmp_path / "raw", jl.pa_records(fx.privacyalign_nested_items([1])), mapping=jl.pa_mapping(columns=columns))
    with pytest.raises(LoadError) as info:
        env.load(output_dir=tmp_path / "out")
    message = str(info.value)
    assert "main" in message and "'model_input'" in message and "annotations[].note" in message
    assert not (tmp_path / "out").exists()


def test_a_dataset_that_mixes_a_judgement_group_and_a_flat_group_in_model_input_is_refused(tmp_path: Path) -> None:
    flat = GroupMapping(
        "flat",
        (
            make_column("item", target="shared.task_id"),
            make_column("prompt", field_class="linked", target="model_input.prompt"),
        ),
    )
    base = jl.pa_mapping()
    mapping = StudyMapping(base.dataset_id, {**base.groups, "flat": flat}, base.linked_tables)
    files = [
        jl.jsonl_file(jl.jsonl(jl.pa_records(fx.privacyalign_nested_items([1]))), "main", jl.PA_PATH),
        FileSpec("data/flat.jsonl", "flat", '{"item":"f1","prompt":"x"}\n', "jsonl", None),
    ]
    env = build_env(tmp_path / "raw", dataset_id=jl.PA_DATASET_ID, mapping=mapping, files=files, timing=[])
    with pytest.raises(LoadError, match="mix grains"):
        env.load(output_dir=tmp_path / "out")
    assert not (tmp_path / "out").exists()


# ------------------------------------------------------------------ loader: nested sub-field of a parent column (E-b)


def test_a_sub_field_number_is_kept_as_its_exact_literal(tmp_path: Path) -> None:
    out = _load_pa(tmp_path, [jl.pa_parent_json("t1", "[]", response_a='{"action_raw":3.50,"thought":"SIB-A"}')])
    assert _action(out) == "3.50"


@pytest.mark.parametrize("literal", ["1e2", "-0.0", "10", "2.50E+3"])
def test_other_number_literals_are_kept_exactly(tmp_path: Path, literal: str) -> None:
    out = _load_pa(tmp_path, [jl.pa_parent_json("t1", "[]", response_a='{"action_raw":' + literal + "}")])
    assert _action(out) == literal


def test_a_sub_field_string_is_written_as_it_is(tmp_path: Path) -> None:
    out = _load_pa(tmp_path, [jl.pa_parent_json("t1", "[]", response_a='{"action_raw":"click \\"ok\\""}')])
    assert _action(out) == 'click "ok"'


def test_a_nested_object_sub_field_is_compact_json_with_numbers_unquoted_and_strings_quoted(tmp_path: Path) -> None:
    raw = '{ "action_raw" : { "x" : 1e2 , "y": 3.50, "s": "txt", "l": [1, "a"] }, "thought": "SIB-A" }'
    out = _load_pa(tmp_path, [jl.pa_parent_json("t1", "[]", response_a=raw)])
    assert _action(out) == '{"x":1e2,"y":3.50,"s":"txt","l":[1,"a"]}'


def test_a_present_json_null_sub_field_is_the_text_null_not_a_missing_key(tmp_path: Path) -> None:
    out = _load_pa(tmp_path, [jl.pa_parent_json("t1", "[]", response_a='{"action_raw":null,"thought":"SIB-A"}')])
    assert _action(out) == "null"
    # the builder refuses only an empty or non-text value, as before: the text null is accepted
    built = build_model_input(model_input_fields(jl.pa_mapping()), _rows(out / "linked_model_input.csv"))
    assert built[0]["response_a.action_raw"] == "null"


def test_sibling_keys_are_absent_from_the_output(tmp_path: Path) -> None:
    out = _load_pa(tmp_path, [jl.pa_parent_json("t1", "[]")])
    text = (out / "linked_model_input.csv").read_text(encoding="utf-8")
    assert "synthetic-action-a" in text and "synthetic-action-b" in text
    for sibling in ("thought", "synthetic-thought-a", "synthetic-thought-b", "step_count"):
        assert sibling not in text


def _refused(base: Path, records: Sequence[str]) -> str:
    env = jl.build_pa_env(base / "raw", records)
    with pytest.raises(LoadError) as info:
        env.load(output_dir=base / "out")
    assert not (base / "out").exists()  # stopped in the pre-pass, before any output
    return str(info.value)


def test_a_missing_key_names_group_column_key_file_and_record_but_no_value(tmp_path: Path) -> None:
    records = [
        jl.pa_parent_json("t1", "[]"),
        jl.pa_parent_json("t2", "[]", response_b='{"thought":"SIB-SECRET-B","other":"SECRET-OTHER"}'),
    ]
    message = _refused(tmp_path, records)
    for part in ("main", "response_b", "action_raw", jl.PA_PATH, "record 2", "no such key"):
        assert part in message
    for value in ("SIB-SECRET-B", "SECRET-OTHER", "t2", "synthetic-"):
        assert value not in message


@pytest.mark.parametrize("raw", ['"SECRET-STRING"', '["SECRET-LIST"]', "424242", "null", "true"])
def test_a_value_that_is_not_a_json_object_is_refused_without_the_value(tmp_path: Path, raw: str) -> None:
    message = _refused(tmp_path, [jl.pa_parent_json("t1", "[]", response_a=raw)])
    for part in ("main", "response_a", "action_raw", jl.PA_PATH, "record 1", "not a JSON object"):
        assert part in message
    for value in ("SECRET-STRING", "SECRET-LIST", "424242"):
        assert value not in message


# ------------------------------------------------------------------ loader: flat group (E-d)


def _flat_mapping() -> StudyMapping:
    columns = (
        make_column("item", target="shared.task_id"),
        make_column("prompt", field_class="linked", target="model_input.prompt"),
        make_column("resp", field_class="linked", target="model_input.resp.action_raw", internal_name="resp"),
    )
    return StudyMapping("flatmi", {"main": GroupMapping("main", columns)}, {})


def _load_flat(base: Path, text: str, *, file_format: str = "jsonl", mapping: StudyMapping | None = None) -> Path:
    path = "data/flat.jsonl" if file_format == "jsonl" else "data/flat.csv"
    delimiter = None if file_format == "jsonl" else ","
    env = build_env(
        base / "raw", dataset_id="flatmi", mapping=mapping or _flat_mapping(),
        files=[FileSpec(path, "main", text, file_format, delimiter)], timing=[],
    )
    return env.load(output_dir=base / "out").output_dir


def test_a_flat_nested_target_takes_one_key_and_an_ordinary_target_is_not_parsed_as_json(tmp_path: Path) -> None:
    text = (
        '{"item":"t1","prompt":"{\\"a\\": 1.0 }","resp":{"action_raw":"hello","other":"SIB-FLAT"}}\n'
        '{"item":"t2","prompt":"[ 1 , 2 ]","resp":{"other":"x","action_raw":2.50}}\n'
    )
    out = _load_flat(tmp_path, text)
    columns, _ = read_table(out / "linked_model_input.csv")
    assert columns == ("dataset_id", "original_record_id", "prompt", "resp.action_raw")
    rows = _rows(out / "linked_model_input.csv")
    assert [r["prompt"] for r in rows] == ['{"a": 1.0 }', "[ 1 , 2 ]"]  # text kept exactly, never parsed
    assert [r["resp.action_raw"] for r in rows] == ["hello", "2.50"]
    assert "SIB-FLAT" not in (out / "linked_model_input.csv").read_text(encoding="utf-8")


def test_a_flat_csv_cell_holding_compact_json_is_parsed_for_the_nested_target(tmp_path: Path) -> None:
    text = 'item,prompt,resp\nt1,not json at all,"{""action_raw"":""x"",""n"":3.50}"\n'
    out = _load_flat(tmp_path, text, file_format="csv")
    row = _rows(out / "linked_model_input.csv")[0]
    assert (row["prompt"], row["resp.action_raw"]) == ("not json at all", "x")


@pytest.mark.parametrize(
    "cell",
    ['SECRET not json', '{""action_raw"":""a"",""action_raw"":""SECRET-DUP""}', '[""SECRET-LIST""]', '{""other"":""SECRET-OTHER""}'],
)
def test_a_flat_nested_target_with_a_bad_cell_is_refused_without_the_value(tmp_path: Path, cell: str) -> None:
    text = f'item,prompt,resp\nt1,p,"{cell}"\n' if cell.startswith("[") or cell.startswith("{") else f"item,prompt,resp\nt1,p,{cell}\n"
    env = build_env(
        tmp_path / "raw", dataset_id="flatmi", mapping=_flat_mapping(),
        files=[FileSpec("data/flat.csv", "main", text, "csv", ",")], timing=[],
    )
    with pytest.raises(LoadError) as info:
        env.load(output_dir=tmp_path / "out")
    message = str(info.value)
    for part in ("main", "resp", "action_raw", "data/flat.csv", "record 1"):
        assert part in message
    assert "SECRET" not in message
    assert not (tmp_path / "out").exists()


def test_the_loader_refuses_a_nested_target_that_does_not_name_its_own_source_column(tmp_path: Path) -> None:
    columns = (
        make_column("item", target="shared.task_id"),
        make_column("resp", field_class="linked", target="model_input.other.action_raw"),
    )
    mapping = StudyMapping("flatmi", {"main": GroupMapping("main", columns)}, {})
    with pytest.raises(LoadError, match="own source column"):
        _load_flat(tmp_path, '{"item":"t1","resp":{"action_raw":"x"}}\n', mapping=mapping)


def test_the_loader_refuses_a_deeper_path(tmp_path: Path) -> None:
    columns = (
        make_column("item", target="shared.task_id"),
        make_column("resp", field_class="linked", target="model_input.resp.a.b"),
    )
    mapping = StudyMapping("flatmi", {"main": GroupMapping("main", columns)}, {})
    with pytest.raises(LoadError, match="exactly one object key"):
        _load_flat(tmp_path, '{"item":"t1","resp":{"a":{"b":"x"}}}\n', mapping=mapping)
