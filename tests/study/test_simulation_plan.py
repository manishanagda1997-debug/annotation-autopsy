"""Plan models, seeded streams and draw helpers of Simulation_Plan v1 (study task 24.2; plan section 19.1)."""
from __future__ import annotations

import ast
import copy
import json
import math
from pathlib import Path

import pytest

from annotation_autopsy.simulation import rng
from annotation_autopsy.simulation.plan import PlanError, block_sha256, canonical_json, parse_plan, read_plan

ROOT = Path(__file__).resolve().parents[2]
PLAN_FILE = ROOT / "data" / "simulated" / "plans" / "simulation_plan_v1.json"
SIMULATION = ROOT / "src" / "annotation_autopsy" / "simulation"
BLOCK_SHA256 = {
    "development": "c6376f9753a43b9fb3aa47df6ee4bd44f190741afb0c22ff879fb4a2437b9434",
    "evaluation": "a29af3695888b1f8d1bd54260615510290ea354c1f7afac532bf21575d086147",
}


@pytest.fixture(scope="module")
def raw_plan() -> dict:
    return json.loads(PLAN_FILE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------- the plan file


def test_the_committed_plan_reads_and_matches_the_parameter_specification() -> None:
    plan, raw = read_plan(PLAN_FILE)
    assert (plan.seeds.development, plan.seeds.evaluation) == (410731, 958264)
    assert sum(block.workers for block in plan.common.roster) == 264 and len(plan.common.roster) == 47
    assert plan.common.reference_duration_ms == (8000, 12000, 18000, 27000, 40500)
    assert len(plan.common.nouns) == 16 and len(plan.common.adjectives) == 8 and len(plan.common.frames) == 6
    assert plan.common.signals["K8"] == ("T4", "L2", "W1") and plan.common.signals["C2"] == ()
    assert raw["groups"]["development"].keys() == raw["groups"]["evaluation"].keys()


@pytest.mark.parametrize("group", ["development", "evaluation"])
def test_plan_parameter_blocks_frozen(raw_plan: dict, group: str) -> None:
    assert block_sha256(raw_plan, group) == BLOCK_SHA256[group]


@pytest.mark.parametrize(("path", "value"), [
    (("t3", "factor"), [0.05, 0.095]), (("t2", "variation"), 0.04), (("c1", "floor_factor"), 0.10),
    (("timing_b0", "break_cap_ms"), 18000000), (("c5", "noun_count"), 8), (("activity_b0", "key_sigma"), 0.65),
    (("c9", "tab_probability"), 0.85), (("a3", "key_sigma"), 0.06),
])
def test_the_evaluation_block_carries_the_declared_shifts(raw_plan: dict, path: tuple[str, str], value: object) -> None:
    assert raw_plan["groups"]["evaluation"][path[0]][path[1]] == value


@pytest.mark.parametrize("seed", [None, "410731", 410731.0, True])
def test_plan_requires_integer_seed(raw_plan: dict, seed: object) -> None:
    broken = copy.deepcopy(raw_plan)
    if seed is None:
        del broken["seeds"]["development"]
    else:
        broken["seeds"]["development"] = seed
    with pytest.raises(PlanError):
        parse_plan(broken)


def _changed(raw_plan: dict, change: str) -> dict:
    broken = copy.deepcopy(raw_plan)
    if change == "same seeds":
        broken["seeds"]["evaluation"] = broken["seeds"]["development"]
    elif change == "extra key":
        broken["common"]["method"] = "x"
    elif change == "missing block key":
        del broken["groups"]["evaluation"]["t4"]
    elif change == "negative sigma":
        broken["groups"]["development"]["t4"]["sigma"] = -0.15
    elif change == "reversed range":
        broken["groups"]["development"]["t3"]["factor"] = [0.08, 0.02]
    elif change == "unknown block":
        broken["common"]["signals"]["Z9"] = []
    elif change == "third group":
        broken["groups"]["extra"] = broken["groups"]["development"]
    return broken


@pytest.mark.parametrize("change", ["same seeds", "extra key", "missing block key", "negative sigma", "reversed range", "unknown block", "third group"])
def test_an_invalid_plan_is_refused(raw_plan: dict, change: str) -> None:
    with pytest.raises(PlanError):
        parse_plan(_changed(raw_plan, change))


def test_a_plan_not_stored_as_canonical_json_is_refused(tmp_path: Path, raw_plan: dict) -> None:
    path = tmp_path / "plan.json"
    path.write_bytes(json.dumps(raw_plan).encode("utf-8"))
    with pytest.raises(PlanError, match="canonical"):
        read_plan(path)
    path.write_bytes(canonical_json(raw_plan).encode("utf-8"))
    assert read_plan(path)[1] == raw_plan
    path.write_bytes(canonical_json(raw_plan).replace("\n", "\r\n").encode("utf-8"))
    with pytest.raises(PlanError, match="canonical"):
        read_plan(path)
    path.write_bytes(b"\xff")
    with pytest.raises(PlanError, match="cannot read"):
        read_plan(path)


def test_a_plan_that_is_not_an_object_is_refused() -> None:
    with pytest.raises(PlanError, match="JSON object"):
        parse_plan([])


def test_the_plan_seed_accessor(raw_plan: dict) -> None:
    plan = parse_plan(raw_plan)
    assert plan.seed("development") == 410731 and plan.seed("evaluation") == 958264


# ---------------------------------------------------------------- streams


@pytest.mark.parametrize(("key", "expected"), [
    ((410731, "timing_noise", "T1-01", 0), 414229636012462263),
    ((958264, "pause", "C2-16", 39), 5311670403213480876),
    ((410731, "roster_order", "-", 0), 6962891444644695838),
    ((958264, "act_events", "K11-04", 9), 1932141216357179865),
    ((410731, "timing_noise", "C1-03", "SIMT-04-2"), 12660291308951993049),
])
def test_stream_key_golden(key: tuple[int, str, str, int | str], expected: int) -> None:
    text = rng.stream_key_text(*key)
    assert text == f"sim-v1|{key[0]}|{key[1]}|{key[2]}|{key[3]}"
    assert rng.stream_seed(text) == expected


@pytest.mark.parametrize("bad", [(True, "s", "T1-01", 0), ("1", "s", "T1-01", 0)])
def test_a_stream_needs_an_integer_seed(bad: tuple) -> None:
    with pytest.raises(TypeError):
        rng.stream_key_text(*bad)


@pytest.mark.parametrize("bad", [(1, "s", "T1-01", -1), (1, "s|x", "T1-01", 0), (1, "s", "", 0), (1, "", "T1-01", 0), (1, "s", "T1-01", True), (1, "s", "T1-01", ""), (1, "s", "T1-01", "a|b"), (1, "s", "T1-01", 1.5)])
def test_a_malformed_stream_key_is_refused(bad: tuple) -> None:
    with pytest.raises(ValueError):
        rng.stream_key_text(*bad)


def test_streams_independent_of_other_streams() -> None:
    def draws_of_b(before: int) -> list[float]:
        a = rng.Stream(410731, "stream_a", "T1-01", 0)
        for _ in range(before):
            a.uniform()
        b = rng.Stream(410731, "stream_b", "T1-01", 0)
        return [b.uniform() for _ in range(100)]

    assert draws_of_b(0) == draws_of_b(10_000)


def _pearson(x: list[float], y: list[float]) -> float:
    mx, my = sum(x) / len(x), sum(y) / len(y)
    cov = sum((a - mx) * (b - my) for a, b in zip(x, y))
    return cov / math.sqrt(sum((a - mx) ** 2 for a in x) * sum((b - my) ** 2 for b in y))


@pytest.mark.parametrize(("first", "second"), [
    ((410731, "timing_noise", "T1-01", 0), (410731, "pause", "T1-01", 0)),
    ((410731, "timing_noise", "T1-01", 0), (410731, "timing_noise", "T1-02", 0)),
    ((410731, "label_noise", "C2-01", 5), (958264, "label_noise", "C2-01", 5)),
])
def test_streams_uncorrelated(first: tuple, second: tuple) -> None:
    a, b = rng.Stream(*first), rng.Stream(*second)
    x = [a.uniform() for _ in range(10_000)]
    y = [b.uniform() for _ in range(10_000)]
    assert abs(_pearson(x, y)) < 0.05


def test_a_stream_counts_its_draws_and_advances_to_a_fixed_budget() -> None:
    s = rng.Stream(410731, "act_events", "A1-01", 0)
    for _ in range(7):
        s.uniform()
    s.skip_to(512)
    assert s.used == 512
    reference = rng.Stream(410731, "act_events", "A1-01", 0)
    for _ in range(512):
        reference.uniform()
    assert s.uniform() == reference.uniform()
    with pytest.raises(ValueError, match="budget"):
        s.skip_to(10)


def test_no_global_random_use() -> None:
    problems = []
    for path in sorted(SIMULATION.rglob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "random" and node.attr != "Random":
                problems.append(f"{path.name}: random.{node.attr}")
            elif isinstance(node, ast.ImportFrom) and node.module == "random":
                problems.append(f"{path.name}: from random import")
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [a.name for a in node.names] + ([node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
                problems.extend(f"{path.name}: imports {n}" for n in names if n.split(".")[0] == "numpy")
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "hash":
                problems.append(f"{path.name}: hash()")
            elif isinstance(node, ast.For) and isinstance(node.iter, (ast.Set, ast.SetComp)):
                problems.append(f"{path.name}: iterates a set")
            elif isinstance(node, ast.For) and isinstance(node.iter, ast.Call) and isinstance(node.iter.func, ast.Name) and node.iter.func.id in ("set", "frozenset"):
                problems.append(f"{path.name}: iterates a set")
    assert problems == []


# ---------------------------------------------------------------- draw helpers


def test_integer_choice_and_ranges() -> None:
    assert [rng.choice_index(u, 4) for u in (0.0, 0.249, 0.25, 0.999999)] == [0, 0, 1, 3]
    with pytest.raises(ValueError):
        rng.choice_index(0.5, 0)
    assert rng.uniform_range(0.5, 2.0, 4.0) == 3.0
    assert rng.integer_range(0.0, 0.4, 3.6) == 1 and rng.integer_range(0.999999, 0.4, 3.6) == 3
    assert rng.integer_range(0.5, 2.2, 2.8) is None


def test_standard_normal_is_box_muller() -> None:
    assert rng.standard_normal(0.0, 0.0) == 0.0
    assert rng.standard_normal(1 - math.exp(-0.5), 0.0) == pytest.approx(1.0)
    z = [rng.standard_normal(rng.Stream(1, "n", "X-01", i).uniform(), rng.Stream(2, "n", "X-01", i).uniform()) for i in range(4000)]
    mean = sum(z) / len(z)
    assert abs(mean) < 0.06 and abs(sum((v - mean) ** 2 for v in z) / len(z) - 1.0) < 0.08


def test_phi_and_its_inverse() -> None:
    assert rng.phi(0.0) == 0.5
    for p in (0.001, 0.1, 0.5, 0.9, 0.999):
        assert rng.phi(rng.phi_inverse(p)) == pytest.approx(p, abs=1e-12)


@pytest.mark.parametrize(("u", "a", "sigma", "expected"), [
    (0.0, math.log(0.12 / 0.30), 0.35, -0.916290731874155),
    (0.5, math.log(0.10 / 0.20), 0.45, 0.03485583215473769),
    (0.999, math.log(0.12 / 0.45), 0.35, 1.0815895755607206),
])
def test_truncated_draw_golden(u: float, a: float, sigma: float, expected: float) -> None:
    assert rng.lower_truncated_normal(u, a, sigma) == pytest.approx(expected, rel=1e-9, abs=1e-12)


@pytest.mark.parametrize(("u", "b", "sigma", "expected"), [
    (0.5, math.log(0.095 / 0.07), 0.35, -0.08480968347318658),
    (0.999, math.log(0.095 / 0.05), 0.35, 0.6373499453716992),
])
def test_truncated_draw_upper_golden(u: float, b: float, sigma: float, expected: float) -> None:
    assert rng.upper_truncated_normal(u, b, sigma) == pytest.approx(expected, rel=1e-9, abs=1e-12)


UNIFORMS = [i / 997 for i in range(997)] + [math.nextafter(1.0, 0.0)]


@pytest.mark.parametrize(("a", "sigma"), [(math.log(0.12 / 0.30), 0.35), (math.log(0.10 / 0.20), 0.45)])
def test_truncated_draw_never_below_floor_and_monotone(a: float, sigma: float) -> None:
    values = [rng.lower_truncated_normal(u, a, sigma) for u in UNIFORMS]
    assert all(v >= a for v in values)
    assert all(later >= earlier for earlier, later in zip(values, values[1:]))


@pytest.mark.parametrize(("b", "sigma"), [(math.log(0.095 / 0.05), 0.35), (math.log(0.095 / 0.07), 0.35)])
def test_truncated_draw_upper_never_above_cap_and_monotone(b: float, sigma: float) -> None:
    values = [rng.upper_truncated_normal(u, b, sigma) for u in UNIFORMS]
    assert all(v <= b for v in values)
    assert all(later >= earlier for earlier, later in zip(values, values[1:]))


def test_sha256_ordering_is_stable_and_draws_nothing() -> None:
    items = [f"SIMT-{f:02d}-1" for f in range(1, 13)]
    order = rng.sha256_order("sim-v1|410731|task_choice|C2-01|1", items)
    assert sorted(order) == sorted(items)
    assert rng.sha256_order("sim-v1|410731|task_choice|C2-01|1", list(reversed(items))) == order
    assert rng.sha256_order("sim-v1|410731|task_choice|C2-02|1", items) != order
    assert rng.sha256_pick("sim-v1|410731|task_choice|C2-01|1", items, 8) == order[:8]
    with pytest.raises(ValueError):
        rng.sha256_pick("k", items, 13)
