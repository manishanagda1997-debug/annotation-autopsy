"""The Split_Plan carries the complete Volume_Group rule (task 16.8). Pure tests.

``SplitVolumeRule`` has the four fields of ``SamplingVolumeRule``. The bounds are optional and default to
None, so a tercile Split_Plan written before the change still validates. One function,
``check_volume_rule``, decides whether a rule can be applied, for the sampler and for the splitter.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError

from annotation_autopsy.ingest.study.docs import SamplingPlan, SplitPlan, read_document, write_document
from annotation_autopsy.ingest.study.worker_ids import VolumeRuleError, assign_volume_groups, check_volume_rule
from tests.fixtures import study_synthetic as fx

TIE = "boundary_value_to_lower_group"
LEGACY_TERCILES = {"kind": "terciles", "tie_rule": TIE}


def bounds(low: Any = 12, medium: Any = 29, **overrides: Any) -> dict[str, Any]:
    return {"kind": "bounds", "low_max": low, "medium_max": medium, "tie_rule": TIE, **overrides}


# ---------------------------------------------------------------- the model


def test_existing_tercile_split_plan_without_the_new_fields_still_validates() -> None:
    plan = fx.split_plan()  # the fixture's rule has only kind and tie_rule
    assert plan.volume_group_rule.low_max is None and plan.volume_group_rule.medium_max is None
    assert plan.volume_group_rule.kind == "terciles"
    assert fx.split_plan_data()["volume_group_rule"] == LEGACY_TERCILES


def test_tercile_split_plan_with_explicit_null_bounds_validates_and_round_trips(tmp_path: Path) -> None:
    plan = fx.split_plan(volume_group_rule={**LEGACY_TERCILES, "low_max": None, "medium_max": None})
    path = tmp_path / "split_plan.json"
    write_document(path, plan)
    assert read_document(path, SplitPlan) == plan
    assert plan.volume_group_rule.low_max is None


def test_split_plan_with_bounds_validates_and_round_trips(tmp_path: Path) -> None:
    plan = fx.split_plan(volume_group_rule=bounds())
    path = tmp_path / "split_plan.json"
    write_document(path, plan)
    loaded = read_document(path, SplitPlan)
    assert (loaded.volume_group_rule.kind, loaded.volume_group_rule.low_max, loaded.volume_group_rule.medium_max) == ("bounds", 12, 29)
    assert '"low_max": 12' in path.read_text(encoding="utf-8")


@pytest.mark.parametrize("bad", ["12", True, [12], {"v": 12}])
def test_bound_types_are_checked_like_the_sampling_plan(bad: object) -> None:
    for field in ("low_max", "medium_max"):
        with pytest.raises(ValidationError):
            fx.sampling_plan(volume_group_rule=bounds(**{field: bad}))
        with pytest.raises(ValidationError):
            fx.split_plan(volume_group_rule=bounds(**{field: bad}))


@pytest.mark.parametrize("value", [0, 12, 12.5, -1])
def test_numeric_bounds_are_accepted_by_both_plans(value: int | float) -> None:
    assert fx.sampling_plan(volume_group_rule=bounds(value, value)).volume_group_rule.low_max == value
    assert fx.split_plan(volume_group_rule=bounds(value, value)).volume_group_rule.low_max == value


def test_unknown_field_in_the_split_rule_is_still_rejected() -> None:
    with pytest.raises(ValidationError):
        fx.split_plan(volume_group_rule={**LEGACY_TERCILES, "high_max": 1})


# ---------------------------------------------------------------- one rule check for both plans

INVALID_RULES = [
    pytest.param(bounds(12, None), id="partial-medium-missing"),
    pytest.param(bounds(None, 29), id="partial-low-missing"),
    pytest.param(bounds(None, None), id="bounds-without-numbers"),
    pytest.param(bounds(30, 29), id="low-above-medium"),
    pytest.param(bounds(tie_rule="other_tie_rule"), id="unsupported-tie-rule"),
    pytest.param({"kind": "quartiles", "low_max": None, "medium_max": None, "tie_rule": TIE}, id="unsupported-kind"),
    pytest.param({"kind": "terciles", "low_max": None, "medium_max": None, "tie_rule": "x"}, id="tercile-unsupported-tie-rule"),
]


@pytest.mark.parametrize("rule", INVALID_RULES)
def test_sampling_and_split_rules_are_refused_with_the_same_error(rule: dict[str, Any]) -> None:
    sampling = fx.sampling_plan(volume_group_rule=rule).volume_group_rule
    split = fx.split_plan(volume_group_rule=rule).volume_group_rule
    with pytest.raises(VolumeRuleError) as from_sampling:
        check_volume_rule(sampling)
    with pytest.raises(VolumeRuleError) as from_split:
        check_volume_rule(split)
    assert str(from_sampling.value) == str(from_split.value)
    with pytest.raises(VolumeRuleError) as grouping:
        assign_volume_groups({"a": 1}, split)
    assert str(grouping.value) == str(from_split.value)


@pytest.mark.parametrize("rule", [bounds(), bounds(5, 5), bounds(12.5, 29.5), LEGACY_TERCILES, {**LEGACY_TERCILES, "low_max": None, "medium_max": None}])
def test_valid_rules_pass_the_check_in_both_plans(rule: dict[str, Any]) -> None:
    check_volume_rule(fx.split_plan(volume_group_rule=rule).volume_group_rule)
    if "low_max" in rule:
        check_volume_rule(fx.sampling_plan(volume_group_rule=rule).volume_group_rule)


def test_equal_bounds_and_the_two_plan_types_give_the_same_groups() -> None:
    counts = {"a": 1, "b": 12, "c": 13, "d": 29, "e": 30}
    expected = {"a": "low", "b": "low", "c": "medium", "d": "medium", "e": "high"}
    assert assign_volume_groups(counts, fx.sampling_plan(volume_group_rule=bounds()).volume_group_rule) == expected
    assert assign_volume_groups(counts, fx.split_plan(volume_group_rule=bounds()).volume_group_rule) == expected


def test_a_tercile_split_plan_groups_workers_without_bounds() -> None:
    counts = {"a": 1, "b": 2, "c": 2, "d": 3, "e": 3, "f": 4}
    groups = assign_volume_groups(counts, fx.split_plan().volume_group_rule)
    assert groups == {"a": "low", "b": "low", "c": "low", "d": "medium", "e": "medium", "f": "high"}


def test_both_plan_documents_still_load_through_the_canonical_reader(tmp_path: Path) -> None:
    sampling_path, split_path = tmp_path / "sampling_plan.json", tmp_path / "split_plan.json"
    write_document(sampling_path, fx.sampling_plan(volume_group_rule=bounds()))
    write_document(split_path, fx.split_plan(volume_group_rule=bounds()))
    sampling, split = read_document(sampling_path, SamplingPlan), read_document(split_path, SplitPlan)
    assert sampling.volume_group_rule.model_dump() == split.volume_group_rule.model_dump()
