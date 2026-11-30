"""Judgement_List loading (task 9.7, step 3; R5.17, R6.13, R6.14, R9.12 to R9.16; Property 45).

All text is invented. No network, no install, no real data. Every refusal test also proves that the
pre-pass stopped the load before any writer, ``mkdir`` or temporary file was used.
"""
from __future__ import annotations

import json
import os
import re
import tempfile
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest import fileio as fileio_module
from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study import loader as loader_module
from annotation_autopsy.ingest.study import tables as tables_module
from annotation_autopsy.ingest.study.field_mapping import GroupMapping
from annotation_autopsy.ingest.study.loader import (
    _JudgementRef,
    _JudgementState,
    derived_annotation_id,
    effective_key,
    split_annotation_id,
)
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_table
from annotation_autopsy.ingest.study.tabular import cell_text, json_id_text, read_json_objects, read_json_records
from tests.fixtures.study_judgement_lists import (
    ALLOWED,
    ATTRIBUTES_NAME,
    DATASET_ID,
    ITEMS_PATH,
    build_jl_env,
    derived_element,
    element_json,
    jl_columns,
    jl_declaration,
    jl_group,
    jl_mapping,
    jsonl,
    jsonl_file,
    list_json,
    parent_json,
    q,
    source_element,
    standard_records,
)
from tests.support.study_loader_env import FileSpec
from tests.support.study_mapping import make_column, parse_mapping, render_mapping

SECRETS = ("keep", "w1", "A-1", "lamps")


# ------------------------------------------------------------------ helpers


def snapshot(root: Path) -> dict[str, bytes | None]:
    """Every path under ``root`` with its bytes (None for a folder)."""
    return {p.relative_to(root).as_posix(): (p.read_bytes() if p.is_file() else None) for p in root.rglob("*")}


def run(env: Any, base: Path) -> tuple[Any, Path, Path]:
    out, attrs = base / "out", base / "attrs" / ATTRIBUTES_NAME
    summary = env.load(output_dir=out, attributes_path=attrs)
    return summary, out, attrs


def rows_of(path: Path) -> list[dict[str, str | None]]:
    columns, rows = read_table(path)
    return [dict(zip(columns, row, strict=True)) for row in rows]


def checks_of(out: Path) -> dict[str, Any]:
    return json.loads((out / "load_checks.json").read_text(encoding="utf-8"))


def install_spies(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Replace every writer, ``mkdir`` and ``os.replace`` by a function that records and fails the test."""
    calls: list[str] = []

    def spy(name: str) -> Any:
        def inner(*args: object, **kwargs: object) -> None:
            calls.append(name)
            raise AssertionError(f"{name} was called")

        return inner

    monkeypatch.setattr(loader_module, "write_table", spy("loader.write_table"))
    monkeypatch.setattr(loader_module, "write_bytes_atomic", spy("loader.write_bytes_atomic"))
    monkeypatch.setattr(tables_module, "write_atomic", spy("tables.write_atomic"))
    monkeypatch.setattr(fileio_module, "write_atomic", spy("fileio.write_atomic"))
    monkeypatch.setattr(Path, "mkdir", spy("Path.mkdir"))
    monkeypatch.setattr(os, "replace", spy("os.replace"))
    return calls


def assert_refused(env: Any, base: Path, monkeypatch: pytest.MonkeyPatch, pattern: str) -> LoadError:
    """The load raises ``LoadError`` matching ``pattern`` and creates nothing, with spies on every writer."""
    out, attrs = base / "out", base / "attrs" / ATTRIBUTES_NAME
    before = snapshot(base)
    calls = install_spies(monkeypatch)
    with pytest.raises(LoadError, match=pattern) as info:
        env.load(output_dir=out, attributes_path=attrs)
    assert calls == []
    assert snapshot(base) == before
    for secret in SECRETS:
        assert secret not in str(info.value)
    return info.value


def one_parent(annotations: str | None, task: str = "t1", **kwargs: Any) -> list[str]:
    return [parent_json(q(task), annotations, **kwargs)]


# ------------------------------------------------------------------ expansion, identity and grains


def test_source_ids_order_task_id_and_grains(tmp_path: Path) -> None:
    env = build_jl_env(tmp_path / "raw")
    summary, out, attrs = run(env, tmp_path)

    shared = rows_of(out / "shared_table.csv")
    assert [(r["task_id"], r["original_record_id"], r["worker_id"], r["label_value"]) for r in shared] == [
        ("synthetic-doc#1 a", "A-1", "w1", "keep"),
        ("synthetic-doc#1 a", "A-2", "w2", "drop"),
        ("7", "A-9", "w1", "keep"),
    ]
    assert {r["dataset_id"] for r in shared} == {DATASET_ID}
    assert {r["dataset_version"] for r in shared} == {env.record.revision}
    assert {r["human_response"] for r in shared} == {None}

    extra = rows_of(out / "linked_extra.csv")  # Record_Grain: keyed by the Annotation_ID
    assert [r["original_record_id"] for r in extra] == ["A-1", "A-2", "A-9"]
    task_info = rows_of(out / "linked_task_info.csv")  # Task_Grain: one row per parent, zero judgements included
    assert [(r["task_id"], r["topic"], r["confidence"]) for r in task_info] == [
        ("synthetic-doc#1 a", "lamps", "0.50"),
        ("doc2", "kites", "0.50"),
        ("7", "boats", "0.50"),
    ]
    assert summary.written == (
        "shared_table.csv", "linked_extra.csv", "linked_task_info.csv", "load_checks.json",
    )
    assert attrs.is_file()


def test_derived_ids_from_task_id_and_position(tmp_path: Path) -> None:
    records = [
        parent_json(q("a#1"), list_json([derived_element("w1"), derived_element("w2")])),
        parent_json(q("a"), list_json([derived_element("w3")])),
        parent_json(q("empty"), "[]"),
    ]
    env = build_jl_env(tmp_path / "raw", records, mapping=jl_mapping(jl_group(element_ids=False)))
    _, out, _ = run(env, tmp_path)
    shared = rows_of(out / "shared_table.csv")
    ids = [r["original_record_id"] for r in shared]
    assert ids == ["a#1#0", "a#1#1", "a#0"]
    assert [split_annotation_id(i) for i in ids] == [("a#1", 0), ("a#1", 1), ("a", 0)]
    assert [r["task_id"] for r in shared] == ["a#1", "a#1", "a"]
    assert [r["original_record_id"] for r in rows_of(out / "linked_extra.csv")] == ids
    assert [r["task_id"] for r in rows_of(out / "linked_task_info.csv")] == ["a#1", "a", "empty"]
    checks = checks_of(out)
    assert checks["annotation_id_basis"] == "derived_position"


def test_derived_check_is_not_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(loader_module, "derived_annotation_id", lambda task_id, position: "same")
    records = one_parent(list_json([derived_element("w1"), derived_element("w2")]))
    env = build_jl_env(tmp_path / "raw", records, mapping=jl_mapping(jl_group(element_ids=False)))
    assert_refused(env, tmp_path, monkeypatch, re.escape("element 1: duplicate Annotation_ID"))


def test_number_element_id_keeps_its_exact_literal(tmp_path: Path) -> None:
    records = one_parent(list_json([element_json(aid="1.50"), element_json(aid="1E2", rater='"w2"')]))
    _, out, _ = run(build_jl_env(tmp_path / "raw", records), tmp_path)
    assert [r["original_record_id"] for r in rows_of(out / "shared_table.csv")] == ["1.50", "1E2"]


def test_nested_and_top_level_values_keep_exact_json(tmp_path: Path) -> None:
    element = element_json(
        score="1E+2", detail='{ "a" : [ 1e2 , 3.50 , "s" ] , "n" : -0.0 , "t" : true , "z" : null }'
    )
    _, out, _ = run(build_jl_env(tmp_path / "raw", one_parent(list_json([element]))), tmp_path)
    (row,) = rows_of(out / "linked_extra.csv")
    assert row["score"] == "1E+2"  # a top-level element number stays its exact literal, unquoted
    assert row["detail"] == '{"a":[1e2,3.50,"s"],"n":-0.0,"t":true,"z":null}'
    assert json.loads(row["detail"] or "")["a"][2] == "s"  # a nested string stays quoted


def test_json_array_file_gives_the_same_rows(tmp_path: Path) -> None:
    text = "[" + ",".join(standard_records()) + "]"
    files = [FileSpec(ITEMS_PATH, "main", text, "json", None)]
    _, out, _ = run(build_jl_env(tmp_path / "raw", files=files), tmp_path)
    assert [r["original_record_id"] for r in rows_of(out / "shared_table.csv")] == ["A-1", "A-2", "A-9"]


def test_research_rows_follow_the_worker_key_rules(tmp_path: Path) -> None:
    records = one_parent(list_json([
        source_element("B-1", "w1"),
        source_element("B-2", "w2", age='"41"'),
        source_element("B-3", "", age='"55"'),
        source_element("B-4", "w3", age='"20"'),
        source_element("B-5", "w3", age='"21"'),
    ]))
    summary, out, attrs = run(build_jl_env(tmp_path / "raw", records), tmp_path)
    assert [r["worker_id"] for r in rows_of(out / "shared_table.csv")][2] == ""  # kept exactly as read
    assert {(r["worker_id"], r["age"]) for r in rows_of(attrs)} == {("w1", "30"), ("w2", "41")}
    assert summary.counts["research_rows_without_usable_worker_id"] == 1
    assert dict(summary.inconsistent_workers) == {"w3": ("age",)}


def test_mapping_files_with_a_judgement_list_pass_the_reader() -> None:
    for mapping in (jl_mapping(), jl_mapping(jl_group(element_ids=False))):
        assert parse_mapping(render_mapping(mapping)).groups["main"].judgement_list is not None


# ------------------------------------------------------------------ empty, absent, null and non-list


def test_empty_list_gives_task_grain_rows_only(tmp_path: Path) -> None:
    records = one_parent("[]", "only")
    summary, out, _ = run(build_jl_env(tmp_path / "raw", records), tmp_path)
    assert rows_of(out / "shared_table.csv") == []
    assert rows_of(out / "linked_extra.csv") == []
    assert [r["task_id"] for r in rows_of(out / "linked_task_info.csv")] == ["only"]
    checks = checks_of(out)
    assert checks["judgement_counts"] == {
        "tasks": 1, "judgements": 0, "tasks_empty_list": 1,
        "tasks_allowed_missing": 0, "tasks_allowed_null": 0, "tasks_allowed_non_list": 0,
    }
    assert checks["element_counts"] == {"main.annotations": 0}
    assert summary.counts["linked_rows.task_info"] == 1


NON_LISTS = [
    pytest.param("{}", id="object"),
    pytest.param(q("[]"), id="string_brackets"),
    pytest.param(q("null"), id="string_null"),
    pytest.param(q("x"), id="string"),
    pytest.param("5", id="number"),
    pytest.param("true", id="boolean"),
]


@pytest.mark.parametrize("value", NON_LISTS)
def test_non_list_value_is_refused_unless_allowed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    refused = build_jl_env(tmp_path / "a" / "raw", one_parent(value))
    assert_refused(refused, tmp_path / "a", monkeypatch, re.escape("record 1: list field 'annotations' is not a list (case: non_list)"))
    monkeypatch.undo()
    allowed = build_jl_env(tmp_path / "b" / "raw", one_parent(value), mapping=jl_mapping(jl_group(allow_non_list=ALLOWED)))
    _, out, _ = run(allowed, tmp_path / "b")
    assert rows_of(out / "shared_table.csv") == []
    assert [r["task_id"] for r in rows_of(out / "linked_task_info.csv")] == ["t1"]
    counts = checks_of(out)["judgement_counts"]
    assert counts["tasks_allowed_non_list"] == 1 and counts["tasks_empty_list"] == 0


def test_real_null_is_refused_unless_allowed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert_refused(
        build_jl_env(tmp_path / "a" / "raw", one_parent("null")), tmp_path / "a", monkeypatch,
        re.escape("record 1: list field 'annotations' is a JSON null (case: null)"),
    )
    monkeypatch.undo()
    allowed = build_jl_env(tmp_path / "b" / "raw", one_parent("null"), mapping=jl_mapping(jl_group(allow_null=ALLOWED)))
    _, out, _ = run(allowed, tmp_path / "b")
    counts = checks_of(out)["judgement_counts"]
    assert counts["tasks_allowed_null"] == 1 and counts["tasks_empty_list"] == 0


def test_absent_list_is_refused_unless_allowed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert_refused(
        build_jl_env(tmp_path / "a" / "raw", one_parent(None)), tmp_path / "a", monkeypatch,
        re.escape("record 1: list field 'annotations' is absent (case: missing)"),
    )
    monkeypatch.undo()
    allowed = build_jl_env(tmp_path / "b" / "raw", one_parent(None), mapping=jl_mapping(jl_group(allow_missing=ALLOWED)))
    _, out, _ = run(allowed, tmp_path / "b")
    counts = checks_of(out)["judgement_counts"]
    assert counts["tasks_allowed_missing"] == 1 and counts["tasks_empty_list"] == 0


def test_an_allowance_covers_only_its_own_case(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mapping = jl_mapping(jl_group(allow_null=ALLOWED))
    cases = {"missing": one_parent(None), "non_list": one_parent("{}")}
    for number, (case, records) in enumerate(cases.items()):
        base = tmp_path / str(number)
        assert_refused(build_jl_env(base / "raw", records, mapping=mapping), base, monkeypatch, f"case: {case}")
        monkeypatch.undo()


def test_cases_are_counted_separately_and_each_task_has_one_task_grain_row(tmp_path: Path) -> None:
    group = jl_group(allow_missing=ALLOWED, allow_null=ALLOWED, allow_non_list=ALLOWED)
    records = [
        parent_json(q("t1"), list_json([source_element("A-1"), source_element("A-2", "w2")])),
        parent_json(q("t2"), "[]"),
        parent_json(q("t3"), None),
        parent_json(q("t4"), "null"),
        parent_json(q("t5"), "{}"),
        parent_json(q("t6"), q("[]")),
        parent_json(q("t7"), q("null")),
    ]
    _, out, _ = run(build_jl_env(tmp_path / "raw", records, mapping=jl_mapping(group)), tmp_path)
    assert checks_of(out)["judgement_counts"] == {
        "tasks": 7, "judgements": 2, "tasks_empty_list": 1,
        "tasks_allowed_missing": 1, "tasks_allowed_null": 1, "tasks_allowed_non_list": 3,
    }
    assert [r["task_id"] for r in rows_of(out / "linked_task_info.csv")] == [f"t{n}" for n in range(1, 8)]
    assert len(rows_of(out / "shared_table.csv")) == 2


# ------------------------------------------------------------------ checks before any output


def _bad_json(text: str) -> list[str]:
    return [text]


REFUSALS = [
    pytest.param(
        [parent_json(q("t1"), "[]"), parent_json(q("t1"), "[]")],
        r"items\.jsonl: record 2: duplicate task ID 't1'; first seen in data/items\.jsonl record 1",
        id="duplicate_task_id",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), source_element("A-1", "w2")])),
        re.escape("record 1 (task ID 't1') element 1: duplicate Annotation_ID"),
        id="duplicate_annotation_id_in_one_parent",
    ),
    pytest.param(
        [parent_json(q("t1"), list_json([source_element("A-1")])), parent_json(q("t2"), list_json([source_element("A-1")]))],
        re.escape("record 2 (task ID 't2') element 0: duplicate Annotation_ID"),
        id="duplicate_annotation_id_across_parents",
    ),
    pytest.param(one_parent("[]", task=""), re.escape("record 1: task ID field 'item' is missing, empty or whitespace-only"), id="empty_task_id"),
    pytest.param(one_parent("[]", task="  \t"), re.escape("task ID field 'item' is missing, empty or whitespace-only"), id="blank_task_id"),
    pytest.param(
        [parent_json(q("t1"), "[]", omit=("item",))],
        re.escape("record 1 keys differ from the mapping: missing ['item'], unexpected []"),
        id="absent_task_id",
    ),
    pytest.param(
        [parent_json(q("t1"), "[]", omit=("topic",))],
        re.escape("missing ['topic']"), id="parent_missing_key",
    ),
    pytest.param(
        [parent_json(q("t1"), "[]", bonus="1")],
        re.escape("record 1 keys differ from the mapping: missing [], unexpected ['bonus']"), id="parent_unexpected_key",
    ),
    pytest.param(one_parent(list_json(["5"])), re.escape("record 1 (task ID 't1') element 0 is not a JSON object"), id="element_not_object"),
    pytest.param(
        one_parent(list_json([element_json(omit=("age",))])),
        re.escape("element 0: keys differ from the mapping: missing ['age'], unexpected []"), id="element_missing_key",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(aid='"A-2"', bonus="1")])),
        re.escape("element 1: keys differ from the mapping: missing [], unexpected ['bonus']"), id="element_extra_key",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(omit=("aid",))])),
        re.escape("element 1: keys differ from the mapping: missing ['aid'], unexpected []"), id="element_id_key_missing",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(aid="null")])),
        re.escape("element 1: element ID field 'aid' is not a JSON string or number"), id="element_id_null",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(aid="true")])),
        re.escape("element ID field 'aid' is not a JSON string or number"), id="element_id_boolean",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(aid='{"k":1}')])),
        re.escape("element ID field 'aid' is not a JSON string or number"), id="element_id_object",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(aid="[1]")])),
        re.escape("element ID field 'aid' is not a JSON string or number"), id="element_id_list",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(aid='""')])),
        re.escape("element 1: element ID field 'aid' is empty or whitespace-only"), id="element_id_empty",
    ),
    pytest.param(
        one_parent(list_json([source_element("A-1"), element_json(aid='" \\t "')])),
        re.escape("element ID field 'aid' is empty or whitespace-only"), id="element_id_whitespace",
    ),
    pytest.param(
        _bad_json('{"item":"a","item":"b","topic":"x","confidence":1,"annotations":[]}'),
        "duplicate key", id="duplicate_key_in_parent",
    ),
    pytest.param(
        one_parent(list_json(['{"aid":"A-1","aid":"A-2"}'])), "duplicate key", id="duplicate_key_in_element",
    ),
    pytest.param(one_parent(list_json([element_json(score="NaN")])), "NaN", id="nan"),
    pytest.param(one_parent(list_json([element_json(score="-Infinity")])), "Infinity", id="infinity"),
    pytest.param(_bad_json("5"), re.escape("record 1 is not a JSON object"), id="record_not_object"),
    pytest.param(_bad_json("{"), "line 1 is not valid JSON", id="invalid_json"),
]


@pytest.mark.parametrize(("records", "pattern"), REFUSALS)
def test_refusals_happen_before_any_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, records: list[str], pattern: str
) -> None:
    env = build_jl_env(tmp_path / "raw", records)
    assert_refused(env, tmp_path, monkeypatch, pattern)


def test_element_error_names_task_id_and_position_never_values(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    records = one_parent(list_json([source_element("A-1"), element_json(aid='""', label='"secret text"')]), task="t#9")
    error = assert_refused(build_jl_env(tmp_path / "raw", records), tmp_path, monkeypatch, "element 1")
    assert "'t#9'" in str(error) and "items.jsonl" in str(error) and "record 1" in str(error)
    assert "secret text" not in str(error)


def test_documented_missing_code_task_id_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    mapping = jl_mapping(jl_group(item_codes=("NA",)))
    env = build_jl_env(tmp_path / "raw", one_parent("[]", task="NA"), mapping=mapping)
    assert_refused(env, tmp_path, monkeypatch, re.escape("task ID field 'item' is missing, empty or whitespace-only"))


def test_documented_missing_code_element_id_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    columns = [
        replace(c, missing_codes=("NONE",), missing_code_source="paper table 2") if c.source_column.endswith(".aid") else c
        for c in jl_columns()
    ]
    mapping = jl_mapping(GroupMapping("main", tuple(columns), jl_declaration()))
    records = one_parent(list_json([source_element("A-1"), source_element("NONE", "w2")]))
    env = build_jl_env(tmp_path / "raw", records, mapping=mapping)
    assert_refused(env, tmp_path, monkeypatch, re.escape("element 1: element ID field 'aid' is a documented missing code"))


def test_judgement_without_parent_is_refused() -> None:
    state = _JudgementState({"main": "derived_position"})
    state.observe(_JudgementRef("main", "f.jsonl", 1, "a", "item"))
    state.observe(_JudgementRef("main", "f.jsonl", 1, "b", "item", position=0, annotation_id="b#0"))
    with pytest.raises(LoadError, match=re.escape("task ID matches no parent record")):
        state.finish()


# ------------------------------------------------------------------ source format and Model_Input


@pytest.mark.parametrize(
    ("file_format", "delimiter", "path", "text"),
    [
        pytest.param("csv", ",", "data/items.csv", "item,annotations\nt1,[]\n", id="csv"),
        pytest.param("tsv", None, "data/items.tsv", "item\tannotations\nt1\t[]\n", id="tsv"),
        pytest.param("parquet", None, "data/items.parquet", "not read\n", id="parquet"),
        pytest.param("tar-member", None, "data/items.tar", "not read\n", id="tar_member"),
    ],
)
def test_a_judgement_group_refuses_a_file_that_is_not_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, file_format: str, delimiter: str | None, path: str, text: str
) -> None:
    files = [FileSpec(path, "main", text, file_format, delimiter)]
    env = build_jl_env(tmp_path / "raw", files=files)
    assert_refused(env, tmp_path, monkeypatch, re.escape(f"{path} ({file_format})"))


def test_one_non_json_file_among_json_files_refuses_the_group(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    files = [jsonl_file(jsonl(standard_records())), FileSpec("data/more.csv", "main", "item\nt9\n", "csv", ",")]
    env = build_jl_env(tmp_path / "raw", files=files)
    assert_refused(env, tmp_path, monkeypatch, re.escape("data/more.csv (csv)"))


def test_a_judgement_group_takes_a_parent_model_input_column_as_one_task_grain_row(tmp_path: Path) -> None:
    columns = [*jl_columns(), make_column("prompt", field_class="linked", target="model_input.prompt")]
    mapping = jl_mapping(GroupMapping("main", tuple(columns), jl_declaration()))
    records = [
        parent_json(q("t1"), list_json([source_element("A-1"), source_element("A-2")]), prompt='"hello"'),
        parent_json(q("t2"), "[]", prompt='"again"'),
    ]
    env = build_jl_env(tmp_path / "raw", records, mapping=mapping)
    _, out, _ = run(env, tmp_path)
    assert rows_of(out / "linked_model_input.csv") == [
        {"dataset_id": DATASET_ID, "task_id": "t1", "prompt": "hello"},
        {"dataset_id": DATASET_ID, "task_id": "t2", "prompt": "again"},
    ]


def test_a_judgement_group_refuses_a_model_input_element_column(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    columns = [*jl_columns(), make_column("annotations[].note", field_class="linked", target="model_input.note")]
    mapping = jl_mapping(GroupMapping("main", tuple(columns), jl_declaration()))
    env = build_jl_env(tmp_path / "raw", [parent_json(q("t1"), "[]")], mapping=mapping)
    error = assert_refused(env, tmp_path, monkeypatch, re.escape("'model_input'"))
    assert "main" in str(error) and "annotations[].note" in str(error)


# ------------------------------------------------------------------ two groups


def _two_group_env(base: Path, first: list[str], second: list[str], *, second_ids: bool = True, **allowed: Any) -> Any:
    mapping = jl_mapping(jl_group("main"), jl_group("second", element_ids=second_ids, **allowed))
    files = [
        jsonl_file(jsonl(first), "main", "data/first.jsonl"),
        jsonl_file(jsonl(second), "second", "data/second.jsonl"),
    ]
    return build_jl_env(base, mapping=mapping, files=files)


def test_two_groups_sum_their_counts_and_keep_one_basis(tmp_path: Path) -> None:
    first = [
        parent_json(q("m1"), list_json([source_element("A-1"), source_element("A-2", "w2")])),
        parent_json(q("m2"), "[]"),
    ]
    second = [
        parent_json(q("s1"), None),
        parent_json(q("s2"), "null"),
        parent_json(q("s3"), "5"),
        parent_json(q("s4"), list_json([source_element("A-9", "w3", age='"20"')])),
    ]
    env = _two_group_env(tmp_path / "raw", first, second, allow_missing=ALLOWED, allow_null=ALLOWED, allow_non_list=ALLOWED)
    _, out, _ = run(env, tmp_path)
    checks = checks_of(out)
    assert checks["annotation_id_basis"] == "source"
    assert checks["judgement_counts"] == {
        "tasks": 6, "judgements": 3, "tasks_empty_list": 1,
        "tasks_allowed_missing": 1, "tasks_allowed_null": 1, "tasks_allowed_non_list": 1,
    }
    assert [r["original_record_id"] for r in rows_of(out / "shared_table.csv")] == ["A-1", "A-2", "A-9"]
    assert [r["task_id"] for r in rows_of(out / "linked_task_info.csv")] == ["m1", "m2", "s1", "s2", "s3", "s4"]


def test_a_task_id_repeated_across_groups_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = [parent_json(q("same"), "[]")]
    second = [parent_json(q("same"), "[]")]
    env = _two_group_env(tmp_path / "raw", first, second)
    assert_refused(env, tmp_path, monkeypatch, re.escape("duplicate task ID 'same'; first seen in data/first.jsonl record 1"))


def test_an_annotation_id_repeated_across_groups_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = [parent_json(q("m1"), list_json([source_element("A-1")]))]
    second = [parent_json(q("s1"), list_json([source_element("A-1", "w2")]))]
    env = _two_group_env(tmp_path / "raw", first, second)
    assert_refused(env, tmp_path, monkeypatch, re.escape("record 1 (task ID 's1') element 0: duplicate Annotation_ID"))


def test_different_annotation_id_bases_are_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    first = [parent_json(q("m1"), list_json([source_element("A-1")]))]
    second = [parent_json(q("s1"), list_json([derived_element("w2")]))]
    env = _two_group_env(tmp_path / "raw", first, second, second_ids=False)
    assert_refused(env, tmp_path, monkeypatch, "different Annotation_ID bases: main \\(source\\), second \\(derived_position\\)")


# ------------------------------------------------------------------ Revision and effective key


def test_revision_and_basis_are_in_load_checks_and_dataset_version(tmp_path: Path) -> None:
    env = build_jl_env(tmp_path / "raw")
    _, out, _ = run(env, tmp_path)
    checks = checks_of(out)
    assert checks["revision"] == {"kind": env.pin.revision_kind, "value": env.pin.revision}
    assert checks["annotation_id_basis"] == "source"
    assert checks["counts"]["shared_rows"] == 3
    assert {r["dataset_version"] for r in rows_of(out / "shared_table.csv")} == {env.record.revision}


def test_two_revisions_give_different_effective_keys(tmp_path: Path) -> None:
    records = [parent_json(q("a"), list_json([derived_element("w1"), derived_element("w2")]))]
    env_one = build_jl_env(tmp_path / "raw", records, mapping=jl_mapping(jl_group(element_ids=False)))
    env_two = replace(
        env_one,
        record=env_one.record.model_copy(update={"revision": "rev-two"}),
        pin=env_one.pin.model_copy(update={"revision": "e" * 40}),
    )
    _, out_one, _ = run(env_one, tmp_path / "one")
    _, out_two, _ = run(env_two, tmp_path / "two")
    rows_one, rows_two = rows_of(out_one / "shared_table.csv"), rows_of(out_two / "shared_table.csv")
    assert [r["original_record_id"] for r in rows_one] == [r["original_record_id"] for r in rows_two] == ["a#0", "a#1"]
    keys = [effective_key(r) for r in (*rows_one, *rows_two)]
    assert len(set(keys)) == len(keys) == 4
    assert checks_of(out_two)["revision"]["value"] == "e" * 40


def test_effective_key_from_a_row_or_a_mapping() -> None:
    row = ("d", "v1", "w", "t", None, None, None, None, None, None, None, None, None, "a#0", "{}")
    assert effective_key(row) == ("d", "v1", "a#0")
    assert effective_key(dict(zip(SHARED_COLUMNS, row, strict=True))) == ("d", "v1", "a#0")
    for bad in (row[:-1], (*row[:1], None, *row[2:])):
        with pytest.raises(LoadError):
            effective_key(bad)


# ------------------------------------------------------------------ stopped loads leave no output


def _count_writes(monkeypatch: pytest.MonkeyPatch, fail_at: int) -> list[int]:
    """Count calls of both writers; call number ``fail_at`` writes the file and then raises OSError."""
    state = [0]
    real_table, real_bytes = loader_module.write_table, loader_module.write_bytes_atomic

    def wrap(real: Any) -> Any:
        def inner(*args: Any, **kwargs: Any) -> None:
            state[0] += 1
            real(*args, **kwargs)
            if state[0] == fail_at:
                raise OSError("injected failure")

        return inner

    monkeypatch.setattr(loader_module, "write_table", wrap(real_table))
    monkeypatch.setattr(loader_module, "write_bytes_atomic", wrap(real_bytes))
    return state


def test_a_write_failure_at_each_stage_leaves_no_file_of_the_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with monkeypatch.context() as clean:
        counter = _count_writes(clean, fail_at=0)
        run(build_jl_env(tmp_path / "count" / "raw"), tmp_path / "count")
    stages = counter[0]
    assert stages == 5  # shared table, two linked tables, the attribute file, load_checks.json
    for stage in range(1, stages + 1):
        base = tmp_path / f"stage{stage}"
        env = build_jl_env(base / "raw")
        out, attrs = base / "out", base / "attrs" / ATTRIBUTES_NAME
        out.mkdir(parents=True)
        attrs.parent.mkdir(parents=True)
        (out / "notes.txt").write_text("not written by the load", encoding="utf-8")
        (out / "shared_table.csv").write_text("older shared table", encoding="utf-8")
        attrs.write_text("older attribute file", encoding="utf-8")
        before = snapshot(base)
        with monkeypatch.context() as failing:
            _count_writes(failing, fail_at=stage)
            with pytest.raises(OSError, match="injected failure"):
                env.load(output_dir=out, attributes_path=attrs)
        assert snapshot(base) == before, f"stage {stage}"


def test_a_failed_restore_names_the_file_and_its_recovery_copy(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = build_jl_env(tmp_path / "raw")
    out, attrs = tmp_path / "out", tmp_path / "attrs" / ATTRIBUTES_NAME
    out.mkdir(parents=True)
    (out / "shared_table.csv").write_bytes(b"older shared table")
    _count_writes(monkeypatch, fail_at=2)  # the second table is written, then the write "fails"
    real_replace = os.replace

    def failing_restore(src: Any, dst: Any) -> None:
        if Path(src).name.endswith(".saved"):
            raise OSError("restore refused")
        real_replace(src, dst)

    monkeypatch.setattr(os, "replace", failing_restore)
    with pytest.raises(OSError, match="injected failure") as info:
        env.load(output_dir=out, attributes_path=attrs)
    notes = getattr(info.value, "__notes__", [])
    assert any("shared_table.csv (recovery copy: .shared_table.csv.saved)" in note for note in notes)
    assert (out / ".shared_table.csv.saved").read_bytes() == b"older shared table"
    assert not (out / "linked_extra.csv").exists()  # the file this run created was still removed


def test_a_failure_with_no_earlier_files_leaves_the_folders_without_any_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env = build_jl_env(tmp_path / "raw")
    out, attrs = tmp_path / "out", tmp_path / "attrs" / ATTRIBUTES_NAME
    _count_writes(monkeypatch, fail_at=5)
    with pytest.raises(OSError, match="injected failure"):
        env.load(output_dir=out, attributes_path=attrs)
    assert [p for p in out.rglob("*") if p.is_file()] == []
    assert [p for p in attrs.parent.rglob("*") if p.is_file()] == []


def test_a_reload_replaces_the_files_and_leaves_no_saved_copy(tmp_path: Path) -> None:
    env = build_jl_env(tmp_path / "raw")
    run(env, tmp_path)
    run(env, tmp_path)
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert names == ["linked_extra.csv", "linked_task_info.csv", "load_checks.json", "shared_table.csv"]
    assert [p.name for p in (tmp_path / "attrs").iterdir()] == [ATTRIBUTES_NAME]


# ------------------------------------------------------------------ the JSON helper


HELPER_TEXTS = {
    "values": '{"a":1e2,"b":3.50,"c":"s","d":null,"e":true,"f":[1,{"g":2.0}],"h":{"i":-0.0}}\n{"a":2}\n\n',
    "duplicate_key": '{"a":1,"a":2}\n',
    "nan": '{"a":NaN}\n',
    "infinity": '{"a":-Infinity}\n',
    "not_object": "5\n",
    "invalid": "{\n",
    "empty": "",
}


@pytest.mark.parametrize("name", list(HELPER_TEXTS))
def test_helper_reads_the_same_records_as_read_json_records(tmp_path: Path, name: str) -> None:
    path = tmp_path / "f.jsonl"
    path.write_text(HELPER_TEXTS[name], encoding="utf-8", newline="")

    def outcome(read: Any) -> tuple[str, Any]:
        try:
            return "ok", [{k: cell_text(v) for k, v in rec.items()} for rec in read(path, "jsonl")]
        except LoadError as error:
            return "error", str(error)

    def text_outcome(read: Any) -> tuple[str, Any]:
        try:
            return "ok", list(read(path, "jsonl"))
        except LoadError as error:
            return "error", str(error)

    assert outcome(read_json_objects) == text_outcome(read_json_records)


def test_helper_reads_json_arrays_and_keeps_parsed_values(tmp_path: Path) -> None:
    path = tmp_path / "f.json"
    path.write_text('[{"n":1e2,"s":"x","l":[3.50]},{"n":2}]', encoding="utf-8")
    first, second = list(read_json_objects(path, "json"))
    assert isinstance(first["l"], list) and json_id_text(first["n"]) == "1e2" and json_id_text(first["s"]) == "x"
    assert json_id_text(first["l"]) is None and json_id_text(None) is None and json_id_text(True) is None
    assert cell_text(first["l"]) == "[3.50]" and cell_text(second["n"]) == "2"
    assert [{k: cell_text(v) for k, v in r.items()} for r in (first, second)] == list(read_json_records(path, "json"))


# ------------------------------------------------------------------ Property 45

TASK_ALPHABET = "#0123456789 ab\u00e9"
NONBLANK_TASK_IDS = st.text(alphabet=TASK_ALPHABET, min_size=1, max_size=6).filter(lambda t: t.strip() != "")
PARENTS = st.lists(st.tuples(NONBLANK_TASK_IDS, st.integers(min_value=0, max_value=3)), min_size=1, max_size=5, unique_by=lambda p: p[0])


@settings(max_examples=200, deadline=None, derandomize=True)
@given(
    st.text(alphabet=TASK_ALPHABET, max_size=8), st.integers(min_value=0, max_value=10**6),
    st.text(alphabet=TASK_ALPHABET, max_size=8), st.integers(min_value=0, max_value=10**6),
)
def test_property_45_encode_and_decode_at_the_last_hash(task_a: str, pos_a: int, task_b: str, pos_b: int) -> None:
    """The empty task ID is allowed here only: this property is about the pure ID text."""
    text_a, text_b = derived_annotation_id(task_a, pos_a), derived_annotation_id(task_b, pos_b)
    assert split_annotation_id(text_a) == (task_a, pos_a)
    assert (text_a == text_b) == ((task_a, pos_a) == (task_b, pos_b))


@settings(max_examples=30, deadline=None, derandomize=True)
@given(PARENTS)
def test_property_45_loaded_rows_and_effective_keys(parents: list[tuple[str, int]]) -> None:
    records = [
        parent_json(q(task), list_json([derived_element(f"w{k}") for k in range(count)]))
        for task, count in parents
    ]
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        env_one = build_jl_env(base / "raw", records, mapping=jl_mapping(jl_group(element_ids=False)))
        env_two = replace(
            env_one,
            record=env_one.record.model_copy(update={"revision": "rev-two"}),
            pin=env_one.pin.model_copy(update={"revision": "f" * 40}),
        )
        loaded = []
        for label, env in (("one", env_one), ("two", env_two)):
            _, out, _ = run(env, base / label)
            loaded.append((rows_of(out / "shared_table.csv"), rows_of(out / "linked_task_info.csv")))
    expected = [(task, f"{task}#{k}") for task, count in parents for k in range(count)]
    for shared, task_grain in loaded:
        assert [(r["task_id"], r["original_record_id"]) for r in shared] == expected  # list order, parent task ID
        assert len({r["original_record_id"] for r in shared}) == len(shared)
        assert [split_annotation_id(r["original_record_id"] or "") for r in shared] == [
            (task, k) for task, count in parents for k in range(count)
        ]
        assert [r["task_id"] for r in task_grain] == [task for task, _ in parents]  # one row per parent
    keys = [effective_key(r) for shared, _ in loaded for r in shared]
    assert len(set(keys)) == len(keys)


@settings(max_examples=10, deadline=None, derandomize=True)
@given(st.text(alphabet=" \t\u00a0", max_size=4))
def test_property_45_a_blank_task_id_stops_the_load_before_any_output(blank: str) -> None:
    records = [parent_json(q("ok"), "[]"), parent_json(q(blank), "[]")]
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        env = build_jl_env(base / "raw", records)
        out = base / "out"
        with pytest.raises(LoadError, match="record 2: task ID field 'item' is missing, empty or whitespace-only"):
            env.load(output_dir=out, attributes_path=base / "attrs" / ATTRIBUTES_NAME)
        assert not out.exists() and not (base / "attrs").exists()


@settings(max_examples=10, deadline=None, derandomize=True)
@given(NONBLANK_TASK_IDS)
def test_property_45_a_repeated_task_id_stops_the_load_before_any_output(task: str) -> None:
    records = [parent_json(q(task), "[]"), parent_json(q(task), "[]")]
    with tempfile.TemporaryDirectory() as folder:
        base = Path(folder)
        env = build_jl_env(base / "raw", records)
        out = base / "out"
        with pytest.raises(LoadError, match="record 2: duplicate task ID"):
            env.load(output_dir=out, attributes_path=base / "attrs" / ATTRIBUTES_NAME)
        assert not out.exists() and not (base / "attrs").exists()
