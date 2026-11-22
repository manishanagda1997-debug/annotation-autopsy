"""Tests for task counts, volume groups and the samplers (task 8.1) and Properties 16 and 17."""

from __future__ import annotations

from collections import Counter
from typing import Any

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.ingest.study.docs import SamplingPlan
from annotation_autopsy.ingest.study.field_mapping import GroupMapping, MappedColumn, StudyMapping
from annotation_autopsy.ingest.study.sampling import (
    SamplingPlanError,
    SplitLeakError,
    Table,
    TaskRecord,
    allocate,
    build_task_records,
    draw_task_sample,
    draw_worker_sample,
    eligible_tasks,
    final_comparison_items,
    tasks_of_workers,
    validate_plan_against_mapping,
)
from annotation_autopsy.ingest.study.worker_ids import (
    VOLUME_GROUPS,
    VolumeRuleError,
    assign_volume_groups,
    count_tasks,
)
from tests.fixtures import study_synthetic as fx


def plan(
    size: int = 4,
    strata: list[str] | None = None,
    seed: int = 1,
    per_group: tuple[int, int, int] = (1, 1, 1),
    worker_seed: int = 2,
    **task: Any,
) -> SamplingPlan:
    base = {
        "seed": seed,
        "sample_size": size,
        "strata_fields": ["task_type"] if strata is None else strata,
        "eligible_rule": {"require_fields": []},
        "allocation": "equal",
        "development_splits": [],
    }
    low, medium, high = per_group
    return fx.sampling_plan(
        task_sample={**base, **task},
        worker_sample={"seed": worker_seed, "per_group": {"low": low, "medium": medium, "high": high}},
    )


def shared(rows: list[tuple[str | None, str | None, str | None]]) -> Table:
    """Rows are (worker_id, task_id, task_type)."""
    return Table(("worker_id", "task_id", "task_type"), tuple(rows))


def terciles() -> Any:
    return fx.sampling_plan().volume_group_rule


def record(task_id: str, stratum: str | None = "a", split: str | None = None) -> TaskRecord:
    return TaskRecord(task_id, stratum, split, False, True)


# ---------------------------------------------------------------- task counts and groups


def test_counts_are_distinct_eligible_tasks_and_excluded_rows_are_reported() -> None:
    rows = [("w1", "t1"), ("w1", "t1"), ("w1", "t2"), ("w1", "t9"), ("w2", "t1"), (None, "t1"), ("", "t2"), ("  ", "t1")]
    result = count_tasks(rows, frozenset({"t1", "t2"}))
    assert dict(result.counts) == {"w1": 2, "w2": 1}
    assert result.excluded_rows == 3


def test_worker_ids_are_not_normalised_and_unusable_rows_are_not_merged() -> None:
    rows = [("A", "t1"), ("a", "t1"), (" A", "t1"), ("007", "t1"), ("NA", "t1"), (None, "t1"), (None, "t2")]
    result = count_tasks(rows, frozenset({"t1", "t2"}))
    assert set(result.counts) == {"A", "a", " A", "007", "NA"}
    assert result.excluded_rows == 2


def test_equal_counts_all_land_in_one_group() -> None:
    counts = {f"w{i}": 5 for i in range(7)}
    groups = assign_volume_groups(counts, terciles())
    assert set(groups) == set(counts)
    assert set(groups.values()) == {"low"}
    result = draw_worker_sample(counts, groups, plan(per_group=(2, 2, 2)))
    assert [s.group for s in result.selected] == ["low", "low"]
    assert {(s.name, s.planned, s.available) for s in result.shortfalls} == {("medium", 2, 0), ("high", 2, 0)}


def test_boundary_counts_go_to_the_lower_group() -> None:
    counts = {"a": 1, "b": 2, "c": 2, "d": 3, "e": 3, "f": 4}
    # n=6: t1 = c[1] = 2, t2 = c[3] = 3
    groups = assign_volume_groups(counts, terciles())
    assert groups == {"a": "low", "b": "low", "c": "low", "d": "medium", "e": "medium", "f": "high"}


def test_explicit_bounds_and_bad_rules() -> None:
    bounds = fx.sampling_plan(
        volume_group_rule={"kind": "bounds", "low_max": 2, "medium_max": 5, "tie_rule": "boundary_value_to_lower_group"}
    ).volume_group_rule
    assert assign_volume_groups({"a": 2, "b": 3, "c": 5, "d": 6}, bounds) == {"a": "low", "b": "medium", "c": "medium", "d": "high"}
    missing = fx.sampling_plan(
        volume_group_rule={"kind": "bounds", "low_max": None, "medium_max": 5, "tie_rule": "boundary_value_to_lower_group"}
    ).volume_group_rule
    with pytest.raises(VolumeRuleError):
        assign_volume_groups({"a": 1}, missing)
    odd = fx.sampling_plan(volume_group_rule={"kind": "terciles", "low_max": None, "medium_max": None, "tie_rule": "x"}).volume_group_rule
    with pytest.raises(VolumeRuleError):
        assign_volume_groups({"a": 1}, odd)
    assert assign_volume_groups({}, terciles()) == {}


def test_worker_shortfall_never_borrows() -> None:
    counts = {"a": 1, "b": 5, "c": 9}
    groups = assign_volume_groups(counts, terciles())
    result = draw_worker_sample(counts, groups, plan(per_group=(2, 1, 1)))
    assert [(s.worker_id, s.group) for s in result.selected] == [("a", "low"), ("b", "medium"), ("c", "high")]
    assert [(s.name, s.planned, s.available) for s in result.shortfalls] == [("low", 2, 1)]


# ---------------------------------------------------------------- task sample


def test_task_shortfall_is_reported_without_borrowing() -> None:
    tasks = [record("a1", "a"), record("a2", "a"), record("a3", "a"), record("b1", "b")]
    result = draw_task_sample(tasks, plan(size=4))
    assert Counter(t.stratum for t in result.selected) == {"a": 2, "b": 1}
    assert [(s.name, s.planned, s.available) for s in result.shortfalls] == [("b", 2, 1)]
    assert allocate({"a": 3, "b": 1}, plan(size=5)) == {"a": 2, "b": 2}
    assert draw_task_sample(tasks, plan(size=5)).unallocated == 1


def test_unsupported_allocation_is_refused() -> None:
    with pytest.raises(SamplingPlanError, match="allocation"):
        allocate({"a": 1}, plan(allocation="proportional"))


def test_eligibility_requires_fields_strata_and_development_split() -> None:
    table = Table(
        ("worker_id", "task_id", "task_type", "label_value"),
        (("w", "t1", "x", "1"), ("w", "t2", "x", None), ("w", "t3", None, "1"), ("w", "t1", "x", "2")),
    )
    p = plan(eligible_rule={"require_fields": ["label_value"]})
    assert [r.task_id for r in eligible_tasks(table, {}, p)] == ["t1"]


def test_strata_and_split_may_come_from_a_linked_table() -> None:
    table = Table(("task_id", "worker_id"), (("t1", "w"), ("t2", "w")))
    linked = {"meta": Table(("task_id", "task_type", "author_split"), (("t1", "x", "train"), ("t2", "x", "test")))}
    p = plan(development_splits=["train"])
    assert [r.task_id for r in eligible_tasks(table, linked, p)] == ["t1"]
    assert [r.author_split for r in build_task_records(table, linked, p)] == ["train", "test"]


def test_forbidden_research_only_demographic_and_unmapped_strata_are_refused() -> None:
    def column(name: str, klass: str) -> MappedColumn:
        return MappedColumn(name, name, klass, "research" if klass == "research_only" else f"shared.{name}", False, "x", (), "none documented", "", "")

    columns = tuple(column(n, k) for n, k in [("task_type", "shared"), ("gold", "linked"), ("secret", "research_only"), ("annotator_gender", "shared")])
    mapping = StudyMapping("synthetic-dataset", {"g": GroupMapping("g", columns)}, {})
    record_doc = fx.dataset_record(strata_forbidden=["gold"])
    validate_plan_against_mapping(plan(), mapping, record_doc)
    for bad, word in [("gold", "forbidden"), ("secret", "research-only"), ("annotator_gender", "demographic"), ("nope", "not in the Field_Mapping")]:
        with pytest.raises(SamplingPlanError, match=word):
            validate_plan_against_mapping(plan(strata=[bad]), mapping, record_doc)
    with pytest.raises(SamplingPlanError, match="differs"):
        validate_plan_against_mapping(fx.sampling_plan(dataset_id="other-dataset"), mapping, record_doc)


def privacyalign_fixture() -> tuple[Table, dict[str, Table]]:
    rows = [(None, f"tr{i}", None) for i in range(6)] + [(None, f"te{i}", None) for i in range(4)]
    table = Table(("worker_id", "task_id", "task_type"), tuple((w, t, "pair") for w, t, _ in rows))
    splits = tuple((t, "train" if t.startswith("tr") else "test") for _, t, _ in rows)
    return table, {"split": Table(("task_id", "author_split"), splits)}


def test_development_sample_stratified_only() -> None:
    table, linked = privacyalign_fixture()
    p = fx.sampling_plan(
        task_sample={
            "seed": 7, "sample_size": 20, "strata_fields": ["task_type"],
            "eligible_rule": {"require_fields": []}, "allocation": "equal", "development_splits": ["train"],
        },
        final_comparison_sample={"enabled": True, "final_splits": ["test"]},
    )
    eligible = eligible_tasks(table, linked, p)
    sample = draw_task_sample(eligible, p)
    assert {t.task_id for t in sample.selected} == {f"tr{i}" for i in range(6)}
    assert all(t.author_split == "train" for t in sample.selected)
    everything = build_task_records(table, linked, p)
    with pytest.raises(SplitLeakError) as caught:
        draw_task_sample(everything, p)
    assert caught.value.task_id.startswith("te")
    final = final_comparison_items(everything, p)
    assert [t.task_id for t in final.items] == [f"te{i}" for i in range(4)]
    assert not {t.task_id for t in final.items} & {t.task_id for t in sample.selected}


# ---------------------------------------------------------------- Property 16

task_rows = st.lists(
    st.tuples(
        st.integers(0, 40),
        st.sampled_from(["a", "b", "c", "d"]),
        st.booleans(),
        st.sampled_from(["train", "test"]),
    ),
    max_size=60,
)


# Feature: study-datasets-collection, Property 16: Task_Sample is eligible, unique, planned and deterministic
@settings(max_examples=100, deadline=None)
@given(rows=task_rows, seed=st.integers(0, 2**31), size=st.integers(0, 24))
def test_task_sample_is_eligible_unique_planned_and_deterministic(rows: list[tuple[int, str, bool, str]], seed: int, size: int) -> None:
    """**Validates: Requirements 11.2, 11.4, 11.5, 11.6, 11.9, 11.10, 25.9**"""
    table = Table(
        ("worker_id", "task_id", "task_type", "label_value"),
        tuple(("w", f"t{n}", kind, "1" if has else None) for n, kind, has, _ in rows),
    )
    splits = Table(("task_id", "author_split"), tuple((f"t{n}", s) for n, _, _, s in rows))
    p = plan(size=size, seed=seed, eligible_rule={"require_fields": ["label_value"]}, development_splits=["train"])
    eligible = eligible_tasks(table, {"s": splits}, p)
    first = draw_task_sample(eligible, p)
    assert first == draw_task_sample(list(eligible), p)

    eligible_ids = {t.task_id for t in eligible}
    chosen = [t.task_id for t in first.selected]
    assert set(chosen) <= eligible_ids
    assert len(chosen) == len(set(chosen))
    assert all(t.author_split == "train" for t in first.selected)

    sizes = Counter(t.stratum for t in eligible)
    planned = allocate({str(k): v for k, v in sizes.items()}, p)
    short = {s.name: s for s in first.shortfalls}
    taken = Counter(t.stratum for t in first.selected)
    for name, quota in planned.items():
        if sizes[name] < quota:
            assert taken[name] == sizes[name] and short[name].planned == quota and short[name].available == sizes[name]
        else:
            assert taken[name] == quota and name not in short


# ---------------------------------------------------------------- Property 17

worker_rows = st.lists(
    st.tuples(
        st.one_of(st.none(), st.sampled_from(["", " ", "w1", "W1", " w1", "w2", "w3", "w4", "007", "NA", "w5", "w6", "w7"])),
        st.integers(0, 12).map(lambda n: f"t{n}"),
    ),
    max_size=80,
)


# Feature: study-datasets-collection, Property 17: Volume groups and Worker_Sample
@settings(max_examples=100, deadline=None)
@given(
    rows=worker_rows,
    eligible_n=st.integers(0, 13),
    seed=st.integers(0, 2**31),
    per_group=st.tuples(st.integers(0, 4), st.integers(0, 4), st.integers(0, 4)),
)
def test_volume_groups_and_worker_sample(rows: list[tuple[str | None, str]], eligible_n: int, seed: int, per_group: tuple[int, int, int]) -> None:
    """**Validates: Requirements 12.3, 12.4, 12.7, 12.11, 12.12, 12.15**"""
    eligible = frozenset(f"t{i}" for i in range(eligible_n))
    result = count_tasks(rows, eligible)
    usable = [(w, t) for w, t in rows if w is not None and w.strip() != ""]
    assert result.excluded_rows == len(rows) - len(usable)
    expected = {w: len({t for x, t in usable if x == w and t in eligible}) for w in {w for w, _ in usable}}
    assert dict(result.counts) == {w: c for w, c in expected.items() if c > 0}

    groups = assign_volume_groups(result.counts, terciles())
    assert set(groups) == set(result.counts)
    assert all(g in VOLUME_GROUPS for g in groups.values())
    assert groups == assign_volume_groups(dict(reversed(list(result.counts.items()))), terciles())
    if len(set(result.counts.values())) == 1:
        assert len(set(groups.values())) == 1

    p = plan(per_group=per_group, worker_seed=seed)
    sample = draw_worker_sample(result.counts, groups, p)
    assert sample == draw_worker_sample(dict(reversed(list(result.counts.items()))), groups, p)
    taken = Counter(s.group for s in sample.selected)
    short = {s.name: s for s in sample.shortfalls}
    for group, planned in zip(VOLUME_GROUPS, per_group, strict=True):
        available = sum(1 for g in groups.values() if g == group)
        assert taken[group] == min(planned, available)
        assert (group in short) == (available < planned)
    names = [s.worker_id for s in sample.selected]
    assert len(names) == len(set(names))
    assert all(s.task_count == result.counts[s.worker_id] and groups[s.worker_id] == s.group for s in sample.selected)
    got = tasks_of_workers(rows, names, eligible)
    assert all(len(got[w]) == result.counts[w] for w in names)
