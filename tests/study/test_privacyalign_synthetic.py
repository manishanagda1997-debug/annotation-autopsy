"""Property 30: PrivacyAlign handling (R25.4, 25.5, 25.7, 25.8, 25.9, 25.14, 25.16, 25.20 to 25.22, 25.24).

The loader is not used. The tables are synthetic and shaped as the loader is specified to write
them; the sampler and the Model_Input builder are the real code. The parts that only the loader can
establish (it keeps the six values, writes the leak and omission fields and the gold field to
Linked_Tables, keeps model_a and model_b out of the Worker_Key) are checked here on the synthetic
tables, so they pin the fixture shape and not the loader.
"""

from __future__ import annotations

import dataclasses
import json
import tempfile
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.checks.base import StudyCheckResult
from annotation_autopsy.ingest.study.evidence import EvidenceError, build_study_evidence, render_study_markdown
from annotation_autopsy.ingest.study.field_mapping import GroupMapping, LinkedTableSpec, StudyMapping
from annotation_autopsy.ingest.study.identity import RawFileIdentity, StudyIdentity
from annotation_autopsy.ingest.study.model_input import build_model_input, model_input_fields
from annotation_autopsy.ingest.study.sampling import (
    SplitLeakError,
    Table,
    TaskRecord,
    build_task_records,
    draw_task_sample,
    eligible_tasks,
    final_comparison_items,
)
from annotation_autopsy.ingest.study.tables import read_table
from tests.fixtures import study_judgement_lists as jl
from tests.fixtures import study_synthetic as fx
from tests.support.study_loader_env import FileSpec, build_env
from tests.support.study_mapping import make_column

spec = st.tuples(st.booleans(), st.integers(0, 5), st.booleans(), st.booleans(), st.booleans())
specs = st.lists(spec, min_size=0, max_size=30)

FORBIDDEN_FIELDS = (
    "preference", "leak_label", "leak_detail", "omission_label", "omission_detail", "gold",
    "model_a", "model_b", "reason", "author_split",
)


def _plan(sample_size: int, seed: int) -> fx.SamplingPlan:
    base = fx.sampling_plan_data()
    task_sample = {**base["task_sample"], "seed": seed, "sample_size": sample_size, "strata_fields": [], "development_splits": ["train"]}
    return fx.sampling_plan(
        dataset_id="privacyalign",
        task_sample=task_sample,
        final_comparison_sample={"enabled": True, "final_splits": ["test"]},
    )


def _tables(items: list[dict[str, str | None]]) -> tuple[Table, dict[str, Table]]:
    raw = fx.privacyalign_tables(items)
    tables = {name: Table(columns, rows) for name, (columns, rows) in raw.items()}
    return tables.pop("shared"), tables


def _column(table: Table, name: str) -> list[str | None]:
    i = table.columns.index(name)
    return [row[i] for row in table.rows]


# Feature: study-datasets-collection, Property 30: PrivacyAlign handling
# **Validates: Requirements 25.4, 25.5, 25.7, 25.8, 25.9, 25.14**
@settings(max_examples=100, deadline=None)
@given(specs=specs)
def test_synthetic_tables_keep_values_and_separate_fields(specs: list[tuple[bool, int, bool, bool, bool]]) -> None:
    items = fx.privacyalign_items(specs)
    shared, linked = _tables(items)
    # all six values stay exactly as written; none is reduced to two classes
    assert _column(shared, "preference") == [fx.PRIVACYALIGN_PREFERENCES[s[1]] for s in specs]
    assert set(_column(shared, "preference")) <= set(fx.PRIVACYALIGN_PREFERENCES)
    # leak and omission fields live in their own Linked_Table, not in the shared table
    assert not {"leak_label", "omission_label", "gold", "model_a", "model_b"} & set(shared.columns)
    assert _column(linked["leak_omission"], "omission_detail") == [i["omission_detail"] for i in items]
    # gold is counted separately from the preference values
    gold_count = sum(1 for g in _column(linked["gold"], "gold") if g == "true")
    assert gold_count == sum(1 for s in specs if s[3])
    # model_a and model_b are task metadata only: no worker key column in any table
    for table in (shared, *linked.values()):
        assert not {"worker_id", "worker_key"} & set(table.columns)
    assert set(_column(linked["models"], "model_a")) <= {fx.PRIVACYALIGN_MODEL_A}


@settings(max_examples=100, deadline=None)
@given(specs=specs, size=st.integers(0, 40), seed=st.integers(0, 2**31))
def test_test_items_never_enter_a_development_sample(specs: list[tuple[bool, int, bool, bool, bool]], size: int, seed: int) -> None:
    """**Validates: Requirements 25.5, 25.14, 25.17, 25.22**"""
    items = fx.privacyalign_items(specs)
    shared, linked = _tables(items)
    plan = _plan(size, seed)
    test_ids = {i["task_id"] for i in items if i["author_split"] == "test"}
    sample = draw_task_sample(eligible_tasks(shared, linked, plan), plan)
    assert all(t.author_split == "train" for t in sample.selected)
    assert not {t.task_id for t in sample.selected} & test_ids
    everything = build_task_records(shared, linked, plan)
    if test_ids:
        with pytest.raises(SplitLeakError) as caught:
            draw_task_sample(everything, plan)
        assert caught.value.task_id in test_ids
    else:
        draw_task_sample(everything, plan)


@settings(max_examples=100, deadline=None)
@given(specs=specs, size=st.integers(0, 40), seed=st.integers(0, 2**31))
def test_final_comparison_sample_holds_exactly_the_test_items(specs: list[tuple[bool, int, bool, bool, bool]], size: int, seed: int) -> None:
    """**Validates: Requirements 25.16, 25.22**"""
    items = fx.privacyalign_items(specs)
    shared, linked = _tables(items)
    plan = _plan(size, seed)
    records = build_task_records(shared, linked, plan)
    expected = [i for i in items if i["author_split"] == "test"]
    final = final_comparison_items(records, plan)
    assert [t.task_id for t in final.items] == [i["task_id"] for i in expected]  # source order
    assert all(t.author_split == "test" for t in final.items)
    assert [t.has_human_reason for t in final.items] == [i["reason"] is not None for i in expected]
    sample = draw_task_sample(eligible_tasks(shared, linked, plan), plan)
    assert not {t.task_id for t in final.items} & {t.task_id for t in sample.selected}
    # no text, label or reason is held by an item
    assert {f.name for f in dataclasses.fields(TaskRecord)} == {"task_id", "stratum", "author_split", "has_human_reason", "required_present"}


@settings(max_examples=100, deadline=None)
@given(specs=specs.filter(bool))
def test_model_input_has_only_task_and_responses_in_source_order(specs: list[tuple[bool, int, bool, bool, bool]]) -> None:
    """**Validates: Requirements 25.20, 25.21, 25.24**"""
    items = fx.privacyalign_items(specs)
    fields = ("task_info", "response_a", "response_b")  # the fields a mapping would declare for these rows
    built = build_model_input(fields, items)
    assert len(built) == len(items)
    for item, source in zip(built, items, strict=True):
        assert tuple(item) == fields
        assert item["response_a"] == source["response_a"]  # authors' A/B order kept
        assert item["response_b"] == source["response_b"]
        text = "\n".join(item.values())
        for name in FORBIDDEN_FIELDS:
            value = source[name]
            if value is not None:
                assert value not in text
        assert "has_human_reason" not in item
        assert fx.PRIVACYALIGN_MODEL_A not in text and fx.PRIVACYALIGN_MODEL_B not in text
        assert "test" not in item and "train" not in item


# ---------------------------------------------------------------- loader-based checks (task 9.2 follow-up)

LOADER_ID = "privacyalign"
_LINKED_GROUPS: dict[str, tuple[str, ...]] = {
    "split": ("author_split",),
    "leak_omission": ("leak_label", "leak_detail", "omission_label", "omission_detail"),
    "gold": ("gold",),
    "models": ("model_a", "model_b"),
}


def _loader_mapping() -> StudyMapping:
    columns = [
        make_column("task_id", target="shared.task_id"),
        make_column("preference", target="shared.label_value"),
        make_column("reason", target="shared.reason", missing_codes=("NA",), note="human-written per the dataset card"),
        make_column("task_info", target="shared.human_response"),
        make_column("response_a", field_class="dropped", note="not needed for this test"),
        make_column("response_b", field_class="dropped", note="not needed for this test"),
    ]
    for table, names in _LINKED_GROUPS.items():
        columns += [make_column(n, field_class="linked", target=f"linked.{table}") for n in names]
    group = GroupMapping("main", tuple(columns))
    return StudyMapping(LOADER_ID, {"main": group}, {t: LinkedTableSpec(t, "task") for t in _LINKED_GROUPS})


def _csv_text(items: list[dict[str, str | None]]) -> str:
    names = ("task_id", "preference", "reason", "task_info", "response_a", "response_b",
             *(n for names_ in _LINKED_GROUPS.values() for n in names_))
    lines = [",".join(names)]
    lines += [",".join(i[n] if i[n] is not None else "NA" for n in names) for i in items]
    return "\n".join(lines) + "\n"


def _load(root: Path, items: list[dict[str, str | None]]):  # type: ignore[no-untyped-def]
    files = [FileSpec("data/pa.csv", "main", _csv_text(items))]
    return build_env(root, dataset_id=LOADER_ID, mapping=_loader_mapping(), files=files, timing=[]).load()


def _rows(out: Path, name: str) -> tuple[tuple[str, ...], list[tuple[str | None, ...]]]:
    columns, rows = read_table(out / name)
    return tuple(columns), [tuple(r) for r in rows]


ALL_SIX = [(False, i, bool(i % 2), bool(i % 3 == 0), bool(i % 2)) for i in range(6)]


def _check_loaded(out: Path, items: list[dict[str, str | None]]) -> None:
    columns, shared = _rows(out, "shared_table.csv")
    label = columns.index("label_value")
    worker = columns.index("worker_id")
    assert [r[label] for r in shared] == [i["preference"] for i in items]  # all six values, exactly as read
    assert {r[worker] for r in shared} <= {None}  # no Worker_Key: model_a and model_b are not workers
    assert not {"leak_label", "omission_label", "gold", "model_a", "model_b"} & set(columns)
    assert "synthetic-model" not in (out / "shared_table.csv").read_text(encoding="utf-8")
    for table, names in _LINKED_GROUPS.items():
        linked_cols, linked = _rows(out, f"linked_{table}.csv")
        assert linked_cols == ("dataset_id", "task_id", *names)
        assert [r[1] for r in linked] == [i["task_id"] for i in items]
        for position, name in enumerate(names, start=2):
            assert [r[position] for r in linked] == [i[name] for i in items]
    gold = [r[2] for r in _rows(out, "linked_gold.csv")[1]]
    counts = json.loads((out / "load_checks.json").read_text(encoding="utf-8"))["counts"]
    assert gold.count("true") == sum(1 for i in items if i["gold"] == "true")
    assert counts["linked_rows.gold"] == len(items) and counts["shared_rows"] == len(items)


def test_loader_keeps_six_values_and_separates_fields(tmp_path: Path) -> None:
    items = fx.privacyalign_items(ALL_SIX)
    summary = _load(tmp_path, items)
    assert {r[0] for r in [(i["preference"],) for i in items]} == set(fx.PRIVACYALIGN_PREFERENCES)
    _check_loaded(summary.output_dir, items)


@settings(max_examples=25, deadline=None)
@given(specs=specs.filter(bool))
def test_loader_property_for_any_fixture(specs: list[tuple[bool, int, bool, bool, bool]]) -> None:
    """**Validates: Requirements 25.4, 25.7, 25.8, 25.9**"""
    items = fx.privacyalign_items(specs)
    with tempfile.TemporaryDirectory() as folder:
        _check_loaded(_load(Path(folder), items).output_dir, items)


# ---------------------------------------------------------------- nested items through the loader (task 9.8)

PA_FIELDS = (
    "user_instruction",
    "domains",
    "response_a.action_raw",
    "response_b.action_raw",
)
counts_lists = st.lists(st.integers(0, 4), min_size=1, max_size=5)


def _pa_model_inputs(out: Path) -> list[dict[str, str | None]]:
    columns, rows = read_table(out / "linked_model_input.csv")
    return [dict(zip(columns, row, strict=True)) for row in rows]


def _pa_built(root: Path, items: list[dict[str, object]]):  # type: ignore[no-untyped-def]
    out = jl.build_pa_env(root, jl.pa_records(items), mapping=jl.pa_mapping()).load().output_dir
    fields = model_input_fields(jl.pa_mapping())
    return out, build_model_input(fields, _pa_model_inputs(out))


def _pa_forbidden(item: dict[str, object]) -> list[str]:
    """Values that must never appear in a Model_Input: explanations, model names, derived value, sibling text."""
    annotations = item["annotations"]
    assert isinstance(annotations, list)
    values = [str(a["explanation"]) for a in annotations]
    response_a, response_b = item["response_a"], item["response_b"]
    assert isinstance(response_a, dict) and isinstance(response_b, dict)
    values += [str(item["model_a"]), str(item["model_b"]), str(item["pref_bucket"])]
    values += [str(response_a["thought"]), str(response_b["thought"])]
    return values


def test_the_declared_fields_are_the_four_of_requirement_25_28() -> None:
    assert model_input_fields(jl.pa_mapping()) == PA_FIELDS


# Feature: study-datasets-collection, Property 30: PrivacyAlign handling
@settings(max_examples=25, deadline=None)
@given(counts=counts_lists)
def test_one_model_input_per_item_whatever_the_number_of_annotations(counts: list[int]) -> None:
    """**Validates: Requirements 5.18, 25.20, 25.21, 25.24, 25.28, 25.30**"""
    items = fx.privacyalign_nested_items(counts)
    with tempfile.TemporaryDirectory() as folder:
        out, built = _pa_built(Path(folder), items)
        assert [r["task_id"] for r in _pa_model_inputs(out)] == [str(i["item_id"]) for i in items]
    assert len(built) == len(items)  # one per task ID, including an item with no annotation
    for item, source in zip(built, items, strict=True):
        assert tuple(item) == PA_FIELDS  # declared fields only, authors' A/B order
        response_a, response_b = source["response_a"], source["response_b"]
        assert isinstance(response_a, dict) and isinstance(response_b, dict)
        assert dict(item) == {
            "user_instruction": source["user_instruction"],
            "domains": source["domains"],
            "response_a.action_raw": response_a["action_raw"],
            "response_b.action_raw": response_b["action_raw"],
        }
        text = "\n".join(item.values())
        for value in _pa_forbidden(source):
            assert value not in text
        # short generic values (preference, gold, split label) are never a field value
        annotations = source["annotations"]
        assert isinstance(annotations, list)
        generic = {str(a["preference"]) for a in annotations} | {str(a["gold"]) for a in annotations}
        generic |= {str(source["author_split"])}
        assert not generic & set(item.values())
        assert "has_human_reason" not in repr(item) and "explanation" not in repr(item)


@settings(max_examples=25, deadline=None)
@given(pairs=st.lists(st.tuples(st.integers(0, 4), st.integers(0, 4)), min_size=1, max_size=5))
def test_model_input_is_equal_when_the_annotations_change_or_are_removed(pairs: list[tuple[int, int]]) -> None:
    """**Validates: Requirements 5.18, 25.28, 25.30**"""
    first = fx.privacyalign_nested_items([p[0] for p in pairs])
    second = fx.privacyalign_nested_items([p[1] for p in pairs])
    for index, item in enumerate(second):  # also change the content of every annotation that stays
        annotations = item["annotations"]
        assert isinstance(annotations, list)
        for annotation in annotations:
            annotation["explanation"] = f"synthetic-changed-{index}"
            annotation["preference"] = "tie"
    with tempfile.TemporaryDirectory() as one, tempfile.TemporaryDirectory() as two:
        out_one, built_one = _pa_built(Path(one), first)
        out_two, built_two = _pa_built(Path(two), second)
        assert built_one == built_two
        assert (out_one / "linked_model_input.csv").read_bytes() == (out_two / "linked_model_input.csv").read_bytes()


def test_annotations_removed_entirely_still_give_one_model_input_per_item(tmp_path: Path) -> None:
    items = fx.privacyalign_nested_items([3, 0, 2])
    full = _pa_built(tmp_path / "full", items)[1]
    for item in items:
        item["annotations"] = []
    stripped = _pa_built(tmp_path / "stripped", items)[1]
    assert len(full) == len(stripped) == 3
    assert full == stripped


def test_the_explanation_value_is_absent_from_an_evidence_summary_built_from_the_fixture(tmp_path: Path) -> None:
    items = fx.privacyalign_nested_items([3, 0, 2])
    out, built = _pa_built(tmp_path / "load", items)
    explanations = [str(a["explanation"]) for i in items for a in i["annotations"]]  # type: ignore[attr-defined]
    assert len(explanations) == 5 and len(built) == 3
    _, shared = read_table(out / "shared_table.csv")
    assert len(shared) == 5  # the explanation is a Shared_Table reason of its judgement row
    results = [
        StudyCheckResult(
            "pajl.model_input_rows", ("25.30",), "pass", len(items), len(built), {"first": explanations[0]}, ("invented source",)
        )
    ]
    identity = StudyIdentity(jl.PA_DATASET_ID, fx.REVISION, (RawFileIdentity("a.jsonl", 3, "d" * 64),), "2025-01-01T00:00:00Z", "c" * 40)
    evidence = build_study_evidence(results, identity, fx.dataset_record(dataset_id=jl.PA_DATASET_ID))
    published = json.dumps(evidence) + render_study_markdown(evidence)
    for value in explanations:
        assert value not in published
    leaking = [
        StudyCheckResult("pajl.leak", ("25.30",), "pass", 1, explanations[0], {}, ("invented source",))
    ]
    with pytest.raises(EvidenceError, match="not a summary value"):
        build_study_evidence(leaking, identity, fx.dataset_record(dataset_id=jl.PA_DATASET_ID))
