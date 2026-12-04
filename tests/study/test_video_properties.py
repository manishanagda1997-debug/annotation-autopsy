"""Property 28: Video_Test timing rules (study task 26.4; R19.5 to R19.8, R19.12, R19.13)."""
from __future__ import annotations

from typing import Any

from hypothesis import given, settings
from hypothesis import strategies as st

from annotation_autopsy.simulation.video import (
    AUTOMATION_ID,
    VideoTestPlan,
    generate_group,
    group_bytes,
    playback_times,
    satisfies,
)
from tests.support.study_video import plan_dict, plan_from

SETTINGS = settings(max_examples=60, deadline=None)

seeds = st.integers(min_value=0, max_value=2**31)


@st.composite
def fraction_pairs(draw: st.DrawFn, low: int = 1, high: int = 90) -> list[float]:
    a = draw(st.integers(low, high - 1))
    b = draw(st.integers(a + 1, high))
    return [a / 100, b / 100]


@st.composite
def int_ranges(draw: st.DrawFn, low: int, high: int) -> list[int]:
    a, b = sorted((draw(st.integers(low, high)), draw(st.integers(low, high))))
    return [a, b]


@st.composite
def control_params(draw: st.DrawFn) -> dict[str, Any]:
    return {
        "overhead_fraction_max": draw(st.integers(0, 30)) / 100,
        "pause_count_range": draw(int_ranges(0, 4)),
        "pause_ms_range": draw(int_ranges(0, 30000)),
        "replay_count_range": draw(int_ranges(0, 3)),
        "replay_fraction_range": draw(fraction_pairs(1, 100)),
    }


@st.composite
def valid_plans(draw: st.DrawFn) -> VideoTestPlan:
    data = plan_dict()
    group_seeds = draw(st.lists(seeds, min_size=2, max_size=2, unique=True))
    data["seeds"] = {"video_length": draw(seeds), "development": group_seeds[0], "evaluation": group_seeds[1]}
    data["tasks_per_worker"] = draw(st.integers(1, 6))
    data["workers_per_pattern"] = draw(st.integers(1, 3))
    step = draw(st.sampled_from([1, 10, 1000]))
    low = draw(st.integers(30000 // step, 60000 // step))
    high = draw(st.integers(low, 600000 // step))
    data["video_length"].update({"min_ms": low * step, "max_ms": high * step, "step_ms": step})
    data["patterns"][AUTOMATION_ID]["shortfall_fraction_range"] = draw(fraction_pairs(1, 90))
    data["patterns"][AUTOMATION_ID]["playback_floor_ms"] = draw(st.integers(1, 1000))
    data["controls"] = {name: draw(control_params()) for name in ("plain_full_watch", "natural_pauses", "replays")}
    return plan_from(data)


@SETTINGS
@given(plan=valid_plans(), group=st.sampled_from(["development", "evaluation"]))
def test_every_worker_meets_the_numeric_definition_of_its_pattern(plan: VideoTestPlan, group: str) -> None:
    generated = generate_group(plan, group)
    assert len(generated.workers) == plan.workers_per_pattern * (1 + len(plan.controls))
    for worker in generated.workers:
        assert len(worker.records) == plan.tasks_per_worker
        assert satisfies(worker.pattern_id, worker.records, plan)
        if worker.pattern_id == AUTOMATION_ID:
            assert all(0 < r.playback_time_ms < r.video_length_ms for r in worker.records)
            low, high = plan.patterns[AUTOMATION_ID].shortfall_fraction_range
            assert all(low - 1e-9 <= (r.video_length_ms - r.playback_time_ms) / r.video_length_ms <= high + 1e-9 for r in worker.records)
            assert all(r.playback_time_ms >= plan.patterns[AUTOMATION_ID].playback_floor_ms for r in worker.records)
        else:
            assert all(r.playback_time_ms >= r.video_length_ms for r in worker.records)


@SETTINGS
@given(plan=valid_plans())
def test_the_three_fields_are_separate_columns_and_output_is_repeatable(plan: VideoTestPlan) -> None:
    first = group_bytes(plan, generate_group(plan, "development"))
    assert first == group_bytes(plan, generate_group(plan, "development"))
    header = first["records.csv"].decode("utf-8").splitlines()[0].split(",")
    assert {"video_length_ms", "playback_time_ms", "submission_time"} <= set(header)
    assert len({header.index(n) for n in ("video_length_ms", "playback_time_ms", "submission_time")}) == 3


@SETTINGS
@given(plan=valid_plans(), other=st.integers(1, 2000))
def test_submission_times_do_not_depend_on_playback_parameters(plan: VideoTestPlan, other: int) -> None:
    data = plan.model_dump(mode="json")
    data["patterns"][AUTOMATION_ID]["playback_floor_ms"] = min(other, plan.patterns[AUTOMATION_ID].playback_floor_ms)
    data["controls"]["replays"]["pause_ms_range"] = [other, other + 5]
    changed = plan_from(data)
    for before, after in zip(generate_group(plan, "evaluation").workers, generate_group(changed, "evaluation").workers, strict=True):
        assert [r.submission_time for r in before.records] == [r.submission_time for r in after.records]


@SETTINGS
@given(rows=st.lists(st.fixed_dictionaries({"submission_time": st.integers(0, 2**40).map(str)}), max_size=40))
def test_rows_with_only_submission_times_yield_no_playback_time(rows: list[dict[str, str]]) -> None:
    assert playback_times(rows) == [None] * len(rows)
    two = [{"submission_time": str(i * 1000)} for i in range(len(rows))]
    assert all(p is None for p in playback_times(two))
