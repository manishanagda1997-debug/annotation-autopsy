"""One Detector per Definition (pattern-analysis Requirement 4.3 to 4.6; Stage 5 task 5.8)."""
from __future__ import annotations

import ast
import json
from collections.abc import Callable
from pathlib import Path

import pytest

from annotation_autopsy.activity.events import CaptureStatus
from annotation_autopsy.patterns.detectors import (
    DOES_NOT_FIRE,
    FIRES,
    INSUFFICIENT,
    UNAVAILABLE,
    detect,
    detect_all,
    read_simulated_workers,
    write_predictions,
)
from annotation_autopsy.patterns.rules import RulesFile, as_definitions, read_rules
from annotation_autopsy.simulation.generate import generate_group, write_group
from annotation_autopsy.simulation.patterns import DEFINITION_IDS, WorkerData
from tests.support.study_sim import ROOT, ev, plan, tasks, worker

PATTERNS = ROOT / "src" / "annotation_autopsy" / "patterns"
RULES = read_rules(ROOT / "data" / "pattern_analysis" / "rules_v1.json")
DEFS = as_definitions(RULES)
LABELS = ["LBL_ALPHA", "LBL_BRAVO", "LBL_CHARLIE", "LBL_DELTA"]


def run(definition: str, w: WorkerData, defs=DEFS):  # noqa: ANN001, ANN201
    return detect(definition, "SIM-D-0001", w, defs, plan().common)


def _quiet(n: int = 20) -> WorkerData:
    t = tasks(reasons=["x" * 40] * n, durations=[20_000] * n)
    return worker(t, {task.task_id: ev(task.task_id, [], 20_000) for task in t})


def _activity(make: Callable[[str], list], n: int = 20) -> WorkerData:
    t = tasks(reasons=["x" * 40] * n, durations=[20_000] * n)
    return worker(t, {task.task_id: make(task.task_id) for task in t})


def _f2(a: str, adj: str, w: str = "alpha") -> str:
    return f"The {a} is {adj} so {w} applies."


LEVELS = [i % 5 + 1 for i in range(40)]
L2_LABELS = ["LBL_ALPHA", "LBL_BRAVO", "LBL_ALPHA", "LBL_CHARLIE", "LBL_DELTA", "LBL_DELTA", "LBL_BRAVO", "LBL_CHARLIE"] * 5
L2_FAMILIES = [(LABELS.index(label) + 1) % 4 + 1 + 4 * (i % 3) for i, label in enumerate(L2_LABELS)]
T5_GAPS = [None] + [2000] * 39
for _p in (10, 20, 30):
    T5_GAPS[_p] = 21_600_000

FIRING = {
    "T1": lambda: worker(tasks(durations=[9000] * 20)),
    "T2": lambda: worker(tasks(durations=[10000, 10200] * 10)),
    "T3": lambda: worker(tasks(durations=[700] * 20, levels=[1] * 20)),
    "T4": lambda: worker(tasks(durations=[14000 if i % 2 else 12000 for i in range(40)], levels=LEVELS)),
    "T5": lambda: worker(tasks(gaps=T5_GAPS)),
    "L1": lambda: worker(tasks(labels=["LBL_BRAVO"] * 20)),
    "L2": lambda: worker(tasks(labels=L2_LABELS, families=L2_FAMILIES)),
    "L3": lambda: worker(tasks(labels=["LBL_ALPHA", "LBL_CHARLIE", "LBL_DELTA"] * 6)),
    "W1": lambda: worker(tasks(reasons=[_f2("amber", "plain")] * 20)),
    "W2": lambda: worker(tasks(reasons=[_f2("amber", "dense" if i % 2 else "plain") if i % 3 else _f2("birch", "plain") for i in range(20)])),
    "A1": lambda: _activity(lambda tid: ev(tid, [("paste", 12_000, 40)], 20_000)),
    "A2": lambda: _activity(lambda tid: ev(tid, [("tab_hidden", 1_000, None), ("tab_visible", 5_000, None), ("paste", 7_000, 40)], 20_000)),
    "A3": lambda: _activity(lambda tid: ev(tid, [("key_interval", 1000 + 120 * i, 120) for i in range(25)], 20_000)),
    "A4": _quiet,
}
NOT_FIRING = {
    "T1": lambda: worker(tasks(durations=[9000] * 19 + [9001])),
    "T2": lambda: worker(tasks(durations=[10000, 12000] * 10)),
    "T3": lambda: worker(tasks(durations=[800] * 20, levels=[1] * 20)),
    "T4": lambda: worker(tasks(durations=[int(8000 * 1.5 ** (lv - 1)) for lv in LEVELS], levels=LEVELS)),
    "T5": lambda: worker(tasks(gaps=[None] + [2000] * 39)),
    "L1": lambda: worker(tasks(labels=["LBL_BRAVO"] * 18 + ["LBL_ALPHA"] * 2)),
    "L2": lambda: worker(tasks(labels=LABELS * 10)),
    "L3": lambda: worker(tasks(labels=["LBL_ALPHA", "LBL_BRAVO"] * 6 + ["LBL_BRAVO", "LBL_ALPHA"] * 4)),
    "W1": lambda: worker(tasks(reasons=[_f2("amber", "plain")] * 18 + [_f2("birch", "plain")] * 2)),
    "W2": lambda: worker(tasks(reasons=[_f2("amber" if i % 2 else "birch", "plain" if i % 3 else "dense") for i in range(20)])),
    "A1": lambda: _activity(lambda tid: ev(tid, [("focus_lost", 2_000, None), ("focus_returned", 6_000, None), ("paste", 12_000, 40)], 20_000)),
    "A2": lambda: _activity(lambda tid: ev(tid, [("tab_hidden", 1_000, None), ("tab_visible", 5_000, None), ("paste", 8_001, 40)], 20_000)),
    "A3": lambda: _activity(lambda tid: ev(tid, [("key_interval", 1000 + 200 * i, 60 if i % 2 else 240) for i in range(25)], 20_000)),
    "A4": lambda: _activity(lambda tid: ev(tid, [("key_interval", 100, 100)], 20_000)),
}


@pytest.mark.parametrize("definition", DEFINITION_IDS)
def test_each_detector_on_planted_records(definition: str) -> None:
    fired = run(definition, FIRING[definition]())
    quiet = run(definition, NOT_FIRING[definition]())
    assert (fired.status, quiet.status) == (FIRES, DOES_NOT_FIRE)
    assert fired.values and fired.reason == ""
    assert json.loads(fired.row()[3]) == dict(fired.values)


@pytest.mark.parametrize("definition", DEFINITION_IDS)
def test_below_the_minimum_data_rule_every_detector_reports_insufficient_data(definition: str) -> None:
    result = run(definition, worker(tasks(durations=[9000] * 14)))
    assert result.status == INSUFFICIENT and result.values == {"records": 14}


def test_unavailable_with_a_reason() -> None:
    assert run("T5", worker(tasks(durations=[9000] * 20, gaps=[None] * 20))).reason == "no submission gaps"
    no_status = WorkerData(tasks(reasons=["x" * 40] * 20))
    assert run("A4", no_status).status == UNAVAILABLE and "capture status" in run("A4", no_status).reason
    w = _quiet()
    disabled = {tid: [CaptureStatus(s.worker_id, s.task_id, s.signal, "disabled", s.source) for s in rows.values()] for tid, rows in w.statuses.items()}
    blocked = worker(w.tasks, {k: list(v) for k, v in w.events.items()}, disabled)
    result = run("A4", blocked)
    assert result.status == UNAVAILABLE and "needed signal" in result.reason


def test_thresholds_come_from_the_rules_file() -> None:
    strict = RULES.model_copy(update={"T2": RULES.T2.model_copy(update={"cv_max": 0.001}), "L1": RULES.L1.model_copy(update={"share_min": 1.0})})
    defs = as_definitions(RulesFile.model_validate(strict.model_dump()))
    assert run("T2", FIRING["T2"](), defs).status == DOES_NOT_FIRE
    assert run("L1", worker(tasks(labels=["LBL_BRAVO"] * 19 + ["LBL_ALPHA"])), DEFS).status == FIRES
    assert run("L1", worker(tasks(labels=["LBL_BRAVO"] * 19 + ["LBL_ALPHA"])), defs).status == DOES_NOT_FIRE


def test_an_unknown_definition_is_refused() -> None:
    with pytest.raises(ValueError):
        run("Z1", _quiet())


def test_several_firing_detectors_are_listed_separately_and_never_added_up() -> None:
    w = worker(tasks(durations=[9000] * 20, labels=["LBL_BRAVO"] * 20, reasons=[_f2("amber", "plain")] * 20))
    results = detect_all({"SIM-D-0001": w}, DEFS, plan().common)
    assert len(results) == 14 and [r.definition for r in results] == list(DEFINITION_IDS)
    # The planted tasks have no activity events and full capture status, so they are also quiet tasks (A4).
    assert sorted(r.definition for r in results if r.status == FIRES) == ["A4", "L1", "T1", "W1"]
    assert all(set(r.values) <= {"records", "distinct_durations", "cv", "tasks_with_reference", "below_threshold", "slope", "long_gaps",
                                 "other_gaps", "short_gaps", "top_label_share", "distinct_labels", "agreement", "distinct_reasons",
                                 "top_reason_share", "frames", "tasks", "tasks_with_signals"} for r in results)


# ---------------------------------------------------------------- ground-truth isolation


# evaluate.py builds the block report after detection and reads the Development_Group ground truth; every
# other module of the package is on the detection path and may not name it.
DETECTION_PATH = sorted(p for p in PATTERNS.glob("*.py") if p.name != "evaluate.py")


@pytest.mark.parametrize("path", sorted(PATTERNS.glob("*.py")), ids=lambda p: p.name)
def test_no_patterns_module_imports_the_generator(path: Path) -> None:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module] + [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [m for m in modules if m.startswith("annotation_autopsy.simulation.generate")]


@pytest.mark.parametrize("path", DETECTION_PATH, ids=lambda p: p.name)
def test_detectors_never_read_ground_truth(path: Path) -> None:
    text = path.read_text(encoding="utf-8")
    assert "ground_truth" not in text
    tree = ast.parse(text)
    modules = [n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module] + [a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names]
    assert not [m for m in modules if m.startswith("annotation_autopsy.simulation.generate")]


@pytest.fixture(scope="module")
def written(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_group(plan(), generate_group(plan(), "development", per_block=1), tmp_path_factory.mktemp("dev"))


def _predict(folder: Path, out: Path) -> bytes:
    write_predictions(out, detect_all(read_simulated_workers(folder), DEFS, plan().common))
    return out.read_bytes()


def test_predictions_independent_of_ground_truth(written: Path, tmp_path: Path) -> None:
    truth = written / "ground_truth.csv"
    present = _predict(written, tmp_path / "a.csv")
    saved = truth.read_bytes()
    truth.unlink()
    absent = _predict(written, tmp_path / "b.csv")
    truth.write_text("worker_id,group,signals,pattern_id,params_json\nSIM-D-0001,development,T1;L1,K1,{}\n", encoding="utf-8")
    altered = _predict(written, tmp_path / "c.csv")
    truth.write_bytes(saved)
    assert present == absent == altered


def test_detectors_on_written_simulated_files_find_exactly_the_planned_signals(written: Path) -> None:
    import csv

    results = detect_all(read_simulated_workers(written), DEFS, plan().common)
    fired: dict[str, set[str]] = {}
    for r in results:
        if r.status == FIRES:
            fired.setdefault(r.worker_id, set()).add(r.definition)
    truth = list(csv.DictReader((written / "ground_truth.csv").open(encoding="utf-8")))
    assert len(truth) == 47
    for row in truth:
        assert fired.get(row["worker_id"], set()) == set(filter(None, row["signals"].split(";"))), row["pattern_id"]


def test_the_simulated_reader_needs_the_record_columns(tmp_path: Path) -> None:
    (tmp_path / "records.csv").write_text("worker_id,task_id\n", encoding="utf-8")
    with pytest.raises(ValueError, match="lacks the columns"):
        read_simulated_workers(tmp_path)
