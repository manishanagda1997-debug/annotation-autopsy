"""Legitimate controls and hard cases of the simulator (study task 24.4; plan sections 9, 10, 14, 17.2, 19.2, 19.4)."""
from __future__ import annotations

import math

import pytest

from annotation_autopsy.simulation import activity as act
from annotation_autopsy.simulation.generate import generate_worker
from annotation_autopsy.simulation.patterns import met_definitions, parse_reason, satisfies
from annotation_autopsy.simulation.rng import lower_truncated_normal, upper_truncated_normal
from annotation_autopsy.simulation.timing import DurationModel
from annotation_autopsy.simulation.writing import generate_reasons
from tests.support.study_sim import context, plan, tasks, worker

GROUPS = ("development", "evaluation")
EDGE_UNIFORMS = (0.0, 1e-12, 0.5, math.nextafter(1.0, 0.0))


def common():
    return plan().common


def _c1_float(group: str, speed: float, level: int, u: float) -> float:
    p = plan().groups[group].c1  # type: ignore[index]
    m = common().reference_duration_ms[level - 1]
    return m * speed * math.exp(lower_truncated_normal(u, math.log(p.floor_factor / speed), p.sigma))


def _h1_float(group: str, level: int, u: float) -> float:
    p = plan().groups[group].h1  # type: ignore[index]
    m = common().reference_duration_ms[level - 1]
    return p.median_factor * m * math.exp(upper_truncated_normal(u, math.log(p.cap_factor / p.median_factor), p.sigma))


# ---------------------------------------------------------------- C1 and H1


@pytest.mark.parametrize("group", GROUPS)
def test_c1_no_float_atom_and_rounded_floor_share(group: str) -> None:
    floor = plan().groups[group].c1.floor_factor  # type: ignore[index]
    values, at_floor = [], 0
    for i in range(10_000):
        ctx = context("C1", f"C1-{i:05d}", group)
        model = DurationModel(ctx)
        level = i % 5 + 1
        m = common().reference_duration_ms[level - 1]
        values.append(_c1_float(group, model.speed, level, ctx.stream("timing_noise", "SIMT-01-1", "timing").uniform()))
        at_floor += model.duration("SIMT-01-1", level) == round(floor * m)
    assert len(set(values)) == len(values)
    assert all(v > 0 for v in values)
    assert at_floor / 10_000 <= 0.005


@pytest.mark.parametrize("speed", [0.20, 0.25, 0.30])
def test_c1_never_below_threshold(speed: float) -> None:
    for level in range(1, 6):
        m = common().reference_duration_ms[level - 1]
        for u in EDGE_UNIFORMS:
            assert not 10 * round(_c1_float("evaluation", speed, level, u)) < m
    for dev_speed in (0.30, 0.375, 0.45):
        for level in range(1, 6):
            m = common().reference_duration_ms[level - 1]
            assert all(round(_c1_float("development", dev_speed, level, u)) >= round(0.12 * m) for u in EDGE_UNIFORMS)


@pytest.mark.parametrize("group", GROUPS)
def test_h1_no_float_atom_rounded_cap_share_and_always_in_t3(group: str) -> None:
    cap_hits, values = 0, []
    for i in range(10_000):
        level = i % 5 + 1
        u = context("H1", f"H1-{i:05d}", group).stream("timing_noise", "SIMT-01-1", "timing").uniform()
        value = _h1_float(group, level, u)
        values.append(value)
        cap_hits += round(value) == round(0.095 * common().reference_duration_ms[level - 1])
    assert len(set(values)) == len(values) and cap_hits / 10_000 <= 0.005
    for level in range(1, 6):
        m = common().reference_duration_ms[level - 1]
        assert all(10 * round(_h1_float(group, level, u)) < m for u in EDGE_UNIFORMS)


# ---------------------------------------------------------------- templates: H5 and C5


@pytest.mark.parametrize("group", GROUPS)
def test_h5_meets_w2_by_construction(group: str) -> None:
    for index in range(1, 1001):
        reasons, params = generate_reasons(context("H5", f"H5-{index:04d}", group), ["LBL_ALPHA"] * 40)
        parsed = [parse_reason(r, common()) for r in reasons]
        assert {p[0] for p in parsed} == {"F3"}
        nouns = {v for _, slots in parsed for v in slots.values()}
        assert len(nouns) <= 4 and all(slots["noun_a"] != slots["noun_b"] for _, slots in parsed)
        w = worker(tasks(reasons=reasons))
        assert satisfies("W2", w, common()) and not satisfies("W1", w, common())


@pytest.mark.parametrize("group", GROUPS)
def test_c5_never_meets_w2(group: str) -> None:
    labels = ["LBL_ALPHA", "LBL_BRAVO", "LBL_CHARLIE", "LBL_DELTA"] * 10
    for index in range(1, 1001):
        reasons, _ = generate_reasons(context("C5", f"C5-{index:04d}", group), labels)
        assert {parse_reason(r, common())[0] for r in reasons} == {"F3"}
        w = worker(tasks(reasons=reasons))
        assert not satisfies("W2", w, common()) and not satisfies("W1", w, common())


def test_c5_evaluation_uses_the_first_eight_nouns() -> None:
    reasons, _ = generate_reasons(context("C5", "C5-01", "evaluation"), ["LBL_ALPHA"] * 40)
    used = {v for r in reasons for v in parse_reason(r, common())[1].values()}
    assert used <= set(common().nouns[:8])


def test_c4_pool_frames_are_distinct_and_reused() -> None:
    reasons, _ = generate_reasons(context("C4", "C4-01", "evaluation"), ["LBL_ALPHA"] * 40)
    assert len(set(reasons)) < 40


# ---------------------------------------------------------------- every control and hard case, whole worker


CONTROLS = ["C1", "C2", "C3", "C4", "C5", "C6", "C7", "C8", "C9", "C10"]
HARD = {"H1": ("T3",), "H2": ("T2",), "H3": ("L1",), "H4": ("L3",), "H5": ("W2",), "H6": ("W1",), "H7": ("T5",),
        "H8": ("T1",), "H9": ("T4",), "H10": ("A2",), "H11": ("A4",), "H12": ("A3", "W1")}


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("block", CONTROLS)
def test_controls_meet_none_of_the_fourteen_definitions(block: str, group: str) -> None:
    for index in range(1, 9):
        w = generate_worker(plan(), group, f"{block}-{index:02d}", block, "SIM-D-0001")
        assert met_definitions(w.data, common()) == ()


@pytest.mark.parametrize("group", GROUPS)
@pytest.mark.parametrize("block", sorted(HARD))
def test_hard_cases_meet_exactly_their_listed_definitions(block: str, group: str) -> None:
    for index in range(1, 5):
        w = generate_worker(plan(), group, f"{block}-{index:02d}", block, "SIM-D-0001")
        assert set(met_definitions(w.data, common())) == set(HARD[block])


# ---------------------------------------------------------------- activity controls


def test_c7_has_at_most_one_paste_and_it_follows_a_copy() -> None:
    for group in GROUPS:
        for i in range(60):
            events = act.task_events(context("C7", group=group), "SIM-D-0001", f"SIMT-{i % 12 + 1:02d}-{i % 5 + 1}", 30_000 + 997 * i, "q" * 50)
            pastes = [e for e in events if e.event_type == "paste"]
            copies = [e for e in events if e.event_type == "copy"]
            assert len(pastes) <= 1 and len(copies) <= 1
            if copies:
                assert pastes and copies[0].at_ms <= pastes[0].at_ms


def test_c9_produces_tab_events_not_focus_events() -> None:
    tab_tasks = 0
    for i in range(60):
        events = act.task_events(context("C9"), "SIM-D-0001", f"SIMT-{i % 12 + 1:02d}-{i % 5 + 1}", 30_000, "q" * 50)
        kinds = {e.event_type for e in events}
        if "tab_hidden" in kinds:
            tab_tasks += 1
            assert "focus_lost" not in kinds
    assert tab_tasks > 20


def test_c9_and_c10_use_their_behaviour_only_from_two_seconds() -> None:
    for block in ("C9", "C10"):
        events = act.task_events(context(block), "SIM-D-0001", "SIMT-01-1", 1_999, "q" * 40)
        assert not any(e.event_type == "tab_hidden" for e in events)
