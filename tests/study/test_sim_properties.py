"""Property 26: simulated workers satisfy their definitions; generation-level tests (study task 24.6; plan section 19.3)."""
from __future__ import annotations

import re
from pathlib import Path

import pytest

from annotation_autopsy.simulation.context import WorkerContext
from annotation_autopsy.simulation.generate import _build, generate_group, public_ids, task_list, write_group
from annotation_autopsy.simulation.patterns import met_definitions
from annotation_autopsy.simulation.plan import SimulationPlan
from tests.support.study_sim import full_group, plan

WORDS = re.compile(r"\b(alpha|bravo|charlie|delta)\b")


# ---------------------------------------------------------------- Property 26


@pytest.mark.parametrize("group", ["development", "evaluation"])
def test_property_26_every_worker_meets_exactly_its_listed_definitions(group: str) -> None:
    for worker in full_group(group).workers:
        assert set(met_definitions(worker.data, plan().common)) == set(plan().common.signals[worker.block]), worker.slot_key


@pytest.mark.parametrize("group", ["development", "evaluation"])
def test_one_percent_rule_holds_no_plain_control_needed_a_retry(group: str) -> None:
    controls = [w for w in full_group(group).workers if w.block.startswith("C")]
    assert len(controls) == 88 and all(sum(w.retries.values()) == 0 for w in controls)


def test_same_seed_gives_byte_identical_output_in_separate_roots(tmp_path: Path) -> None:
    outputs = []
    for name in ("first", "second"):
        (tmp_path / name / "data" / "pattern_analysis").mkdir(parents=True)
        (tmp_path / name / "data" / "pattern_analysis" / "freeze_record.json").write_text("{}", encoding="utf-8")
        folder = write_group(plan(), generate_group(plan(), "evaluation", per_block=2), tmp_path / name)
        outputs.append({p.name: p.read_bytes() for p in sorted(folder.iterdir())})
    assert outputs[0] == outputs[1]


# ---------------------------------------------------------------- perturbations


def _with_block(changes: dict[str, dict[str, object]], group: str = "development") -> SimulationPlan:
    base = plan()
    block = base.groups[group]  # type: ignore[index]
    updated = block.model_copy(update={k: getattr(block, k).model_copy(update=v) if isinstance(v, dict) else v for k, v in changes.items()})
    return base.model_copy(update={"groups": {**base.groups, group: updated}})


def _columns(the_plan: SimulationPlan, blocks: list[str]) -> dict[str, dict[str, list]]:
    out = {}
    for w in generate_group(the_plan, "development", only_blocks=blocks, per_block=2).workers:
        t = w.data.tasks
        out[w.slot_key] = {
            "durations": [x.duration_ms for x in t], "gaps": [x.gap_ms for x in t], "labels": [x.label for x in t],
            "reasons": [x.reason for x in t], "slots": [WORDS.sub("<word>", x.reason) for x in t],
        }
    return out


BLOCKS = ["T1", "T2", "T4", "T5", "C1", "C2", "C3", "C4", "C5", "C6", "L1", "L3", "W1", "W2", "H9", "K7", "K8"]


def test_timing_perturbation_leaves_labels_and_reasons_identical() -> None:
    before = _columns(plan(), BLOCKS)
    after = _columns(_with_block({"timing_b0": {"sigma": 0.40}, "t4": {"sigma": 0.12}, "c1": {"sigma": 0.30}, "t2": {"variation": 0.02}}), BLOCKS)
    assert any(before[k]["durations"] != after[k]["durations"] for k in before)
    assert all(before[k]["labels"] == after[k]["labels"] and before[k]["reasons"] == after[k]["reasons"] for k in before)


def test_label_perturbation_leaves_timing_and_reason_slots_identical() -> None:
    before = _columns(plan(), BLOCKS)
    after = _columns(_with_block({"label_deviation": (0.30, 0.30, 0.30, 0.30, 0.30), "c6": {"agreement": 0.90}}), BLOCKS)
    assert any(before[k]["labels"] != after[k]["labels"] for k in before)
    assert all(before[k]["durations"] == after[k]["durations"] and before[k]["gaps"] == after[k]["gaps"] for k in before)
    assert all(before[k]["slots"] == after[k]["slots"] for k in before)


def test_a_label_change_reaches_activity_only_through_the_reason_length() -> None:
    """B0 reasons carry the label word, so a label change can change the reason length and with it the typing
    events; with the reason length unchanged, the events of a task are identical."""
    base, changed = plan(), _with_block({"label_deviation": (0.30, 0.30, 0.30, 0.30, 0.30)})
    a = {w.slot_key: w.data for w in generate_group(base, "development", only_blocks=["C2"], per_block=3).workers}
    b = {w.slot_key: w.data for w in generate_group(changed, "development", only_blocks=["C2"], per_block=3).workers}
    same_length = different_length = 0
    for key in a:
        for before, after in zip(a[key].tasks, b[key].tasks):
            if len(before.reason) == len(after.reason):
                same_length += 1
                assert a[key].events[before.task_id] == b[key].events[after.task_id]
            else:
                different_length += 1
                assert a[key].events[before.task_id] != b[key].events[after.task_id]
    assert same_length and different_length


def test_writing_perturbation_leaves_timing_and_labels_identical() -> None:
    before = _columns(plan(), BLOCKS)
    after = _columns(_with_block({"c4": {"reuse_probability": 0.2}, "c5": {"noun_count": 10}}), BLOCKS)
    assert any(before[k]["reasons"] != after[k]["reasons"] for k in before)
    assert all(before[k]["durations"] == after[k]["durations"] and before[k]["labels"] == after[k]["labels"] for k in before)


def test_draw_alignment_changing_the_break_probability_moves_no_other_draw() -> None:
    before = _columns(plan(), BLOCKS)
    after = _columns(_with_block({"timing_b0": {"break_probability": 0.5}}), BLOCKS)
    assert any(before[k]["gaps"] != after[k]["gaps"] for k in before)
    assert all(before[k]["durations"] == after[k]["durations"] and before[k]["labels"] == after[k]["labels"]
               and before[k]["reasons"] == after[k]["reasons"] for k in before)
    for k in before:
        for g0, g1 in zip(before[k]["gaps"], after[k]["gaps"]):
            assert (g0 is None) == (g1 is None)


def _without(block_names: set[str]) -> SimulationPlan:
    base = plan()
    common = base.common.model_copy(update={
        "roster": tuple(b for b in base.common.roster if b.block not in block_names),
        "signals": {k: v for k, v in base.common.signals.items() if k not in block_names},
        "original_slots": base.common.original_slots,
    })
    return base.model_copy(update={"common": common})


def test_roster_removing_a_block_leaves_every_other_worker_identical() -> None:
    reduced = _without({"C9"})
    full = {w.slot_key: w.data for w in generate_group(plan(), "development", only_blocks=BLOCKS + ["C9"], per_block=1).workers}
    small = {w.slot_key: w.data for w in generate_group(reduced, "development", only_blocks=BLOCKS, per_block=1).workers}
    assert set(small) == set(full) - {"C9-01"}
    assert all(small[k].tasks == full[k].tasks for k in small)


def test_original_public_ids_do_not_change_with_the_activity_slots() -> None:
    ids = public_ids(plan(), "development")
    assert all(int(ids[k][-4:]) <= 184 for k in ids if not k.split("-")[0] in {"A1", "A2", "A3", "A4", "C7", "C8", "C9", "C10", "H10", "H11", "H12", "K9", "K10", "K11"})
    reduced = _without({"C9"})
    reduced_ids = public_ids(reduced.model_copy(update={"common": reduced.common}), "development")
    assert all(reduced_ids[k] == ids[k] for k in reduced_ids if int(ids[k][-4:]) <= 184)


def test_seed_only_swapping_the_seeds_changes_every_worker() -> None:
    swapped = plan().model_copy(update={"seeds": plan().seeds.model_copy(update={"development": 958264, "evaluation": 410731})})
    a = {w.slot_key: w.data for w in generate_group(plan(), "development", per_block=2).workers}
    b = {w.slot_key: w.data for w in generate_group(swapped, "development", per_block=2).workers}
    assert all(a[k].tasks != b[k].tasks for k in a)


def test_guard_isolation_a_timing_retry_leaves_the_other_dimensions_identical() -> None:
    base = plan()
    for block in ("C2", "K8", "A3"):
        ctx = WorkerContext(base.seed("development"), "development", f"{block}-01", block, base.common, base.groups["development"])
        tasks = task_list(ctx)
        first, _ = _build(ctx, "SIM-D-0001", tasks)
        ctx.salts["timing"] = 1
        second, _ = _build(ctx, "SIM-D-0001", tasks)
        assert [t.duration_ms for t in first.tasks] != [t.duration_ms for t in second.tasks]
        assert [(t.task_id, t.label, t.reason) for t in first.tasks] == [(t.task_id, t.label, t.reason) for t in second.tasks]
        ctx.salts["timing"], ctx.salts["writing"] = 0, 1
        third, _ = _build(ctx, "SIM-D-0001", tasks)
        assert [(t.duration_ms, t.gap_ms, t.label) for t in first.tasks] == [(t.duration_ms, t.gap_ms, t.label) for t in third.tasks]
