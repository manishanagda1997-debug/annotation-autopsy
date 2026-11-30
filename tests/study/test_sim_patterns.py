"""Pattern definitions and pattern generators of the simulator (study task 24.3; plan sections 6 to 8, 14, 19.2, 19.4)."""
from __future__ import annotations

import math

import pytest

from annotation_autopsy.activity.events import check_capture_status, check_event_order
from annotation_autopsy.simulation import activity as act
from annotation_autopsy.simulation.generate import generate_worker, task_list
from annotation_autopsy.simulation.patterns import (
    DEFINITION_IDS,
    away_periods,
    below_t3_threshold,
    has_cycle,
    least_squares_slope,
    met_definitions,
    parse_reason,
    population_cv,
    satisfies,
)
from annotation_autopsy.simulation.writing import Reason, generate_reasons, shown_slots
from tests.support.study_sim import context, ev, plan, tasks, worker

LABELS = ["LBL_ALPHA", "LBL_BRAVO", "LBL_CHARLIE", "LBL_DELTA"]


def common():
    return plan().common


# ---------------------------------------------------------------- small statistics


def test_statistics_helpers() -> None:
    assert population_cv([2, 2, 2]) == 0.0
    assert population_cv([1, 3]) == pytest.approx(0.5)
    assert least_squares_slope([1, 2, 3], [2, 4, 6]) == pytest.approx(2.0)
    assert least_squares_slope([1, 1], [2, 3]) is None
    assert has_cycle(["a", "b", "a", "b"], [2]) and not has_cycle(["a", "b", "b", "a", "a", "b"], [2, 3])


def test_an_unknown_definition_is_refused() -> None:
    with pytest.raises(ValueError):
        satisfies("Z9", worker(tasks(durations=[1] * 3)), common())


# ---------------------------------------------------------------- timing definitions


def test_t1_planted() -> None:
    assert satisfies("T1", worker(tasks(durations=[9000] * 15)), common())
    assert not satisfies("T1", worker(tasks(durations=[9000] * 14)), common())
    assert not satisfies("T1", worker(tasks(durations=[9000] * 14 + [9001])), common())


def test_t2_planted() -> None:
    assert satisfies("T2", worker(tasks(durations=[10000, 10200] * 10)), common())
    assert not satisfies("T2", worker(tasks(durations=[10000] * 20)), common())
    assert not satisfies("T2", worker(tasks(durations=[10000, 12000] * 10)), common())


def test_t3_uses_integer_rule() -> None:
    c = common()
    assert not below_t3_threshold(800, 8000, 10) and below_t3_threshold(799, 8000, 10)
    assert not below_t3_threshold(4050, 40500, 10) and below_t3_threshold(4049, 40500, 10)
    nine = [799] * 9 + [800]
    assert satisfies("T3", worker(tasks(durations=nine, levels=[1] * 10)), c)
    assert not satisfies("T3", worker(tasks(durations=[799] * 8 + [800] * 2, levels=[1] * 10)), c)


def test_t4_planted() -> None:
    levels = [i % 5 + 1 for i in range(40)]
    flat = [14000 if i % 2 else 12000 for i in range(40)]
    assert satisfies("T4", worker(tasks(durations=flat, levels=levels)), common())
    rising = [int(8000 * 1.5 ** (lv - 1)) for lv in levels]
    assert not satisfies("T4", worker(tasks(durations=rising, levels=levels)), common())
    assert not satisfies("T4", worker(tasks(durations=[14000] * 40, levels=levels)), common())


def test_t5_planted() -> None:
    gaps = [None] + [2000] * 39
    for p in (10, 20, 30):
        gaps[p] = 21_600_000
    assert satisfies("T5", worker(tasks(gaps=gaps)), common())
    gaps[30] = 21_599_999
    assert not satisfies("T5", worker(tasks(gaps=gaps)), common())


# ---------------------------------------------------------------- label definitions


def _families_for(labels: list[str], agree: bool) -> list[int]:
    out = []
    for i, label in enumerate(labels):
        index = LABELS.index(label)
        out.append(index + 1 + 4 * (i % 3) if agree else (index + 1) % 4 + 1 + 4 * (i % 3))
    return out


def test_l1_planted() -> None:
    assert satisfies("L1", worker(tasks(labels=["LBL_BRAVO"] * 19 + ["LBL_ALPHA"], families=[2] * 20)), common())
    assert not satisfies("L1", worker(tasks(labels=["LBL_BRAVO"] * 18 + ["LBL_ALPHA"] * 2, families=[2] * 20)), common())


def test_l2_planted() -> None:
    labels = ["LBL_ALPHA", "LBL_BRAVO", "LBL_ALPHA", "LBL_CHARLIE", "LBL_DELTA", "LBL_DELTA", "LBL_BRAVO", "LBL_CHARLIE"] * 5
    w = worker(tasks(labels=labels, families=_families_for(labels, agree=False)))
    assert satisfies("L2", w, common())
    assert not satisfies("L2", worker(tasks(labels=labels, families=_families_for(labels, agree=True))), common())
    cyclic = LABELS * 10
    assert not satisfies("L2", worker(tasks(labels=cyclic, families=_families_for(cyclic, agree=False))), common())
    skew = labels[:-1] + ["LBL_ALPHA"]
    assert not satisfies("L2", worker(tasks(labels=skew, families=_families_for(skew, agree=False))), common())


def test_l3_planted() -> None:
    assert satisfies("L3", worker(tasks(labels=["LBL_ALPHA", "LBL_CHARLIE", "LBL_DELTA"] * 6)), common())
    assert not satisfies("L3", worker(tasks(labels=["LBL_ALPHA"] * 18)), common())
    assert not satisfies("L3", worker(tasks(labels=["LBL_ALPHA", "LBL_BRAVO"] * 7)), common())


# ---------------------------------------------------------------- writing definitions


F2 = "The {a} is {adj} so {w} applies."


def _f2(a: str, adj: str, w: str = "alpha") -> str:
    return F2.format(a=a, adj=adj, w=w)


def test_parse_reason_reads_frame_and_shown_slots() -> None:
    assert parse_reason("The amber is  plain so alpha applies.", common()) == ("F2", {"noun_a": "amber", "adj": "plain"})
    assert parse_reason("Something else entirely.", common()) is None


def test_w1_planted() -> None:
    same = _f2("amber", "plain")
    assert satisfies("W1", worker(tasks(reasons=[same] * 19 + [_f2("birch", "plain")])), common())
    assert not satisfies("W1", worker(tasks(reasons=[same] * 18 + [_f2("birch", "plain")] * 2)), common())
    assert satisfies("W1", worker(tasks(reasons=[same.replace(" is ", "  is ")] + [same] * 19)), common())


def test_w2_definition_planted_cases() -> None:
    template = [_f2("amber", "dense" if i % 2 else "plain") if i % 3 else _f2("birch", "plain") for i in range(20)]
    assert satisfies("W2", worker(tasks(reasons=template)), common())
    assert not satisfies("W2", worker(tasks(reasons=template[:14])), common())
    assert not satisfies("W2", worker(tasks(reasons=[_f2("amber", "plain")] * 20)), common())
    second_frame = template[:-1] + ["Because the amber looks plain, I went with alpha."]
    assert not satisfies("W2", worker(tasks(reasons=second_frame)), common())
    both_changed = template[:-1] + [_f2("cobalt", "faint")]
    assert not satisfies("W2", worker(tasks(reasons=both_changed)), common())
    words_only = [_f2("amber", "plain", w) for w in ["alpha", "bravo"] * 10]
    assert satisfies("W2", worker(tasks(reasons=words_only)), common()), "only the shown slots are compared, not the label word"
    words_and_slot = [_f2("amber" if i % 2 else "birch", "plain" if i % 3 else "dense", "bravo" if i % 2 else "alpha") for i in range(20)]
    assert not satisfies("W2", worker(tasks(reasons=words_and_slot)), common())


# ---------------------------------------------------------------- activity definitions


def _activity_worker(make: callable, n_tasks: int = 20, reason_length: int = 40):
    reason = "x" * reason_length
    t = tasks(reasons=[reason] * n_tasks, durations=[20_000] * n_tasks)
    return worker(t, {task.task_id: make(task.task_id) for task in t})


def test_a1_planted() -> None:
    def paste(tid):
        return ev(tid, [("paste", 12_000, 40)], 20_000)

    def away_before(tid):
        return ev(tid, [("focus_lost", 2_000, None), ("focus_returned", 6_000, None), ("paste", 12_000, 40)], 20_000)

    assert satisfies("A1", _activity_worker(paste), common())
    assert not satisfies("A1", _activity_worker(away_before), common())
    assert not satisfies("A1", _activity_worker(paste, n_tasks=14), common())


def test_a2_planted() -> None:
    def away_paste(tid):
        return ev(tid, [("tab_hidden", 1_000, None), ("tab_visible", 5_000, None), ("paste", 7_000, 40)], 20_000)

    def late_paste(tid):
        return ev(tid, [("tab_hidden", 1_000, None), ("tab_visible", 5_000, None), ("paste", 8_001, 40)], 20_000)

    assert satisfies("A2", _activity_worker(away_paste), common())
    assert not satisfies("A2", _activity_worker(late_paste), common())


def test_a3_planted() -> None:
    def even(tid):
        return ev(tid, [("key_interval", 1000 + 120 * i, 120) for i in range(25)], 20_000)

    def uneven(tid):
        return ev(tid, [("key_interval", 1000 + 200 * i, 60 if i % 2 else 240) for i in range(25)], 20_000)

    def squeezed(tid):
        return ev(tid, [("key_interval", 1000 + 2 * i, 2) for i in range(25)], 20_000)

    assert satisfies("A3", _activity_worker(even), common())
    assert not satisfies("A3", _activity_worker(uneven), common())
    assert not satisfies("A3", _activity_worker(squeezed), common())


def test_a4_and_unavailable_signals() -> None:
    def quiet(tid):
        return ev(tid, [], 20_000)

    w = _activity_worker(quiet)
    assert satisfies("A4", w, common())
    disabled = {tid: [s if s.signal != "paste" else type(s)(s.worker_id, s.task_id, s.signal, "disabled", s.source) for s in rows.values()]
                for tid, rows in w.statuses.items()}
    assert not satisfies("A4", worker(w.tasks, {k: list(v) for k, v in w.events.items()}, disabled), common())
    switched = {t.task_id: ev(t.task_id, [("tab_hidden", 10, None), ("tab_visible", 20, None)], 20_000) for t in w.tasks}
    assert not satisfies("A4", worker(w.tasks, switched), common())


def test_away_periods_pair_each_leave_with_its_return() -> None:
    events = ev("t", [("focus_lost", 10, None), ("tab_hidden", 20, None), ("focus_returned", 50, None), ("tab_visible", 70, None)], 100)
    assert away_periods(events) == [(10, 50), (20, 70)]


# ---------------------------------------------------------------- generators meet their definitions alone


@pytest.mark.parametrize("group", ["development", "evaluation"])
@pytest.mark.parametrize("block", ["T1", "T2", "T3", "T4", "T5", "L1", "L2", "L3", "W1", "W2", "A1", "A2", "A3", "A4"])
def test_each_pattern_meets_its_definition_alone(block: str, group: str) -> None:
    for index in range(1, 7):
        w = generate_worker(plan(), group, f"{block}-{index:02d}", block, "SIM-D-0001")
        assert met_definitions(w.data, common()) == (block,), w.slot_key


def test_w2_changes_exactly_one_shown_slot_and_forces_positions() -> None:
    for group in ("development", "evaluation"):
        frames_seen = set()
        for index in range(1, 120):
            ctx = context("W2", f"W2-{index:02d}", group)
            reasons, params = generate_reasons(ctx, ["LBL_ALPHA"] * 40)
            frames_seen.add(params["frame"])
            base = params["base"]
            parsed = [parse_reason(r, common())[1] for r in reasons]
            shown = list(base)
            for position, slots in enumerate(parsed, start=1):
                changed = [s for s in shown if slots[s] != base[s]]
                assert len(changed) == 1
                if position == 1:
                    assert changed == [shown[0]]
                if position == 2:
                    assert changed == [shown[1]]
                if all(s.startswith("noun") for s in shown):
                    assert slots["noun_a"] != slots["noun_b"]
            assert reasons[0] != reasons[1]
        assert frames_seen == set(common().frames)


@pytest.mark.parametrize("group", ["development", "evaluation"])
def test_w2_holds_by_construction(group: str) -> None:
    for index in range(1, 1001):
        ctx = context("W2", f"W2-{index:04d}", group)
        reasons, params = generate_reasons(ctx, ["LBL_ALPHA"] * 40)
        t = tasks(reasons=reasons)
        assert satisfies("W2", worker(t), common()) and not satisfies("W1", worker(t), common())
        values = [parse_reason(r, common())[1] for r in reasons]
        for slot, base in params["base"].items():
            assert any(v[slot] == base for v in values)


def test_reason_edit_fixed_draw_count() -> None:
    ctx = context("W2", "W2-01")
    base = Reason("F1", (("noun_a", "amber"), ("noun_b", "birch")), "alpha")
    from annotation_autopsy.simulation import writing

    used = []
    original = ctx.stream

    def spy(name, index, dimension):
        stream = original(name, index, dimension)
        if name == "reason_edit":
            used.append(stream)
        return stream

    ctx.stream = spy  # type: ignore[method-assign]
    for position in (1, 2, 3, 17):
        writing._template_edit(ctx, base, position, {"noun_a": common().nouns, "noun_b": common().nouns, "adj": common().adjectives})
    assert [s.used for s in used] == [2, 2, 2, 2]


def test_every_frame_shows_two_of_three_slots() -> None:
    assert {name: len(shown_slots(text)) for name, text in common().frames.items()} == {f"F{i}": 2 for i in range(1, 7)}


# ---------------------------------------------------------------- activity generator mechanics


def test_fitting_rule() -> None:
    assert act.fit_intervals([], 50) == []
    assert act.fit_intervals([10, 20], 100) == [10, 20]
    fitted = act.fit_intervals([300] * 65, 88)
    assert all(v >= 1 for v in fitted) and sum(fitted) <= 88
    squeezed = act.fit_intervals([100, 300], 50)
    assert squeezed[0] < squeezed[1] and sum(squeezed) <= 50


@pytest.mark.parametrize("duration", [160, 333, 999, 1000, 1999, 2000, 4999, 5000, 7500, 40500])
@pytest.mark.parametrize("block", ["C2", "A1", "A2", "A3", "A4", "C7", "C8", "C9", "C10", "H10", "H11", "H12"])
def test_short_and_boundary_durations_keep_every_event_inside_the_task(block: str, duration: int) -> None:
    for group in ("development", "evaluation"):
        ctx = context(block, group=group)
        for reason in ("x" * 35, "y" * 66):
            events = act.task_events(ctx, "SIM-D-0001", "SIMT-01-1", duration, reason)
            check_event_order(events)
            margin = act.end_margin(ctx, duration)
            assert events[0].event_type == "task_start" and events[-1].event_type == "submit" and events[-1].at_ms == duration
            assert all(0 <= e.at_ms <= duration - margin for e in events[1:-1])
            assert all(e.value >= 1 for e in events if e.event_type == "key_interval")
            assert check_capture_status(act.capture_status("SIM-D-0001", "SIMT-01-1", events), events) == []


@pytest.mark.parametrize("block", ["A1", "A4", "H11"])
def test_no_typing_patterns_write_no_key_interval(block: str) -> None:
    events = act.task_events(context(block), "SIM-D-0001", "SIMT-01-1", 20_000, "z" * 50)
    assert not [e for e in events if e.event_type == "key_interval"]


def test_one_typed_character_writes_no_key_interval() -> None:
    ctx = context("C2")
    task = act.TaskActivity(10_000)
    act._type(task, ctx.stream("act_events", "SIMT-01-1", "activity"), 100, 9_000, 1, act._typing_model(ctx, "B0"), None)
    assert task.items == []


def test_the_activity_stream_advances_by_exactly_512_draws() -> None:
    ctx = context("C2")
    seen = []
    original = ctx.stream

    def spy(name, index, dimension):
        stream = original(name, index, dimension)
        seen.append(stream)
        return stream

    ctx.stream = spy  # type: ignore[method-assign]
    for reason in ("a" * 35, "b" * 66, ""):
        act.task_events(ctx, "SIM-D-0001", "SIMT-02-3", 30_000, reason)
    assert [s.used for s in seen] == [512, 512, 512]


def test_task_choice_gives_eight_families_per_level_and_h_cases_their_tasks() -> None:
    chosen = task_list(context("C2"))
    assert len(chosen) == 40 and all(sum(1 for _, _, lv in chosen if lv == level) == 8 for level in range(1, 6))
    h3 = task_list(context("H3"))
    assert len(h3) == 15 and len({(f - 1) % 4 for _, f, _ in h3}) == 1
    h4 = task_list(context("H4"))
    assert len(h4) == 40 and [(f - 1) % 4 for _, f, _ in h4[:8]] == [0, 1, 2, 3, 0, 1, 2, 3]


def test_activity_kind_of_combinations() -> None:
    assert act.activity_kind(context("K9")) == "A1" and act.activity_kind(context("K1")) == "B0"
    assert math.isclose(act.end_margin(context("C2"), 160), 8)
    assert all(d in DEFINITION_IDS for d in ("A1", "T1", "W2"))


def test_a4_collection_failed_signal_never_counts_as_a_quiet_task() -> None:
    def quiet(tid):
        return ev(tid, [], 20_000)

    w = _activity_worker(quiet)
    for signal in ("typing", "window_focus", "application_switch"):
        failed = {tid: [s if s.signal != signal else type(s)(s.worker_id, s.task_id, s.signal, "collection_failed", s.source) for s in rows.values()]
                  for tid, rows in w.statuses.items()}
        assert not satisfies("A4", worker(w.tasks, {k: list(v) for k, v in w.events.items()}, failed), common()), signal


@pytest.mark.parametrize("block", ["A2", "H10"])
def test_a2_and_h10_fall_back_to_activity_b0_when_the_cap_leaves_too_little_away_time(block: str, monkeypatch: pytest.MonkeyPatch) -> None:
    ctx = context(block)
    short = act.task_events(ctx, "SIM-D-0001", "SIMT-01-1", 1_200, "q" * 40)
    assert not [e for e in short if e.event_type in ("focus_lost", "focus_returned")]
    assert [e for e in short if e.event_type == "key_interval"], "the fallback types the reason as Activity B0 does"
    calls: list[str] = []
    original = act._typed_task

    def spy(ctx_, kind, *args):
        calls.append(kind)
        return original(ctx_, kind, *args)

    monkeypatch.setattr(act, "_typed_task", spy)
    act.task_events(ctx, "SIM-D-0001", "SIMT-01-1", 1_200, "q" * 40)
    assert calls == ["B0"]
    calls.clear()
    long = act.task_events(ctx, "SIM-D-0001", "SIMT-01-1", 30_000, "q" * 40)
    assert calls == [] and [e.event_type for e in long][1:4] == ["focus_lost", "focus_returned", "paste"]


def test_t3_uses_per_task_references_on_real_data_and_skips_tasks_without_one() -> None:
    from annotation_autopsy.simulation.patterns import WorkerData

    t = tasks(durations=[700] * 9 + [5000] * 3, levels=[1] * 12)
    refs = {task.task_id: 8000 for task in t[:10]}
    assert satisfies("T3", WorkerData(t, t3_references=refs), common())
    assert not satisfies("T3", WorkerData(t, t3_references={task.task_id: 8000 for task in t}), common())
    assert not satisfies("T3", WorkerData(t, t3_references={}), common())
