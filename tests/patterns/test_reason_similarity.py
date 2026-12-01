"""The descriptive reason similarity of the simulated workers (simulation plan, section 8) and its evaluation step."""
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest

import reason_similarity as script
from annotation_autopsy.patterns.evaluate import EVALUATION_FOLDER
from annotation_autopsy.patterns.freeze import EVALUATION_RECORD, FreezeError, append_evaluation_line, check_evaluation_step, sha256_file
from annotation_autopsy.report import reason_similarity as measure
from tests.support.study_freeze import fill_items, frozen_root

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- the measure by hand


def test_words_are_lower_cased_runs_of_letters_and_digits() -> None:
    assert measure.word_set("After checking the nectar, the Meadow!") == frozenset({"after", "checking", "the", "nectar", "meadow"})
    assert measure.word_set("T3-05 and t3 05") == frozenset({"t3", "05", "and"})
    assert measure.word_set("... !!") == frozenset()


@pytest.mark.parametrize(
    ("a", "b", "expected"),
    [
        ("alpha beta gamma", "gamma beta alpha", 1.0),  # identical word sets
        ("alpha beta", "gamma delta", 0.0),  # disjoint
        ("alpha beta gamma", "beta gamma delta", 0.5),  # 2 shared of 4
        ("alpha", "alpha beta gamma delta", 0.25),  # 1 shared of 4
        ("the the alpha", "alpha the", 1.0),  # a repeated word counts once
    ],
)
def test_resemblance_by_hand(a: str, b: str, expected: float) -> None:
    assert measure.resemblance(measure.word_set(a), measure.word_set(b)) == pytest.approx(expected)


def test_an_empty_word_set_has_no_resemblance() -> None:
    with pytest.raises(ValueError):
        measure.resemblance(frozenset(), frozenset({"a"}))


def test_worker_mean_over_every_unordered_pair_and_a_reason_without_words_is_counted_apart() -> None:
    mean, usable, pairs, no_word = measure.worker_mean(["a b c", "b c d", "a b c", "?!"])
    # pairs: (1, 2) 0.5, (1, 3) 1.0, (2, 3) 0.5
    assert mean == pytest.approx(2 / 3) and (usable, pairs, no_word) == (3, 3, 1)
    assert measure.worker_mean(["only one"]) == (None, 1, 0, 0)
    assert measure.worker_mean([]) == (None, 0, 0, 0)


def test_summarise_by_hand_each_worker_counts_once() -> None:
    reasons = {"w1": ["a b", "a b", "a b"], "w2": ["a b", "c d"], "w3": ["x y"], "w4": ["p q", "p r"]}
    patterns = {"w1": "W1", "w2": "W1", "w3": "W1", "w4": "B0"}
    table = measure.summarise(reasons, patterns)
    assert table["W1"] == {
        "workers": 3, "workers_left_out_fewer_than_two_reasons": 1, "reasons_used": 6, "reasons_left_out_no_word": 0,
        "pairs": 4, "mean_of_worker_means": 0.5, "lowest_worker_mean": 0.0, "highest_worker_mean": 1.0,
    }
    assert table["B0"]["mean_of_worker_means"] == pytest.approx(round(1 / 3, 6)) and table["B0"]["pairs"] == 1
    assert list(table) == ["B0", "W1"]


def test_records_and_ground_truth_must_name_the_same_workers() -> None:
    with pytest.raises(ValueError):
        measure.summarise({"w1": ["a", "b"]}, {"w2": "W1"})


def _write_records(path: Path, rows: list[tuple[str, str, str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(["worker_id", "task_id", "reason", "timing_meaning"])
        for worker, task, reason in rows:
            writer.writerow([worker, task, reason, "simulated_duration_ms"])
            writer.writerow([worker, task, reason, "simulated_submission_gap_ms"])


def test_repeated_rows_of_one_task_give_one_reason_and_a_conflict_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "records.csv"
    _write_records(path, [("w1", "t1", "a b"), ("w1", "t2", "a c")])
    assert measure.read_reasons(path) == {"w1": ["a b", "a c"]}
    with path.open("a", encoding="utf-8", newline="") as handle:
        handle.write("w1,t1,something else,simulated_duration_ms\n")
    with pytest.raises(ValueError):
        measure.read_reasons(path)


def test_the_document_has_no_threshold_no_verdict_and_no_worker_id() -> None:
    table = measure.summarise({"SIM-E-0001": ["a b", "a c"]}, {"SIM-E-0001": "W2"})
    text = json.dumps(measure.document("evaluation", table, [("records.csv", "0" * 64)]))
    assert "SIM-E-0001" not in text and "threshold\":" not in text and "fires" not in text
    assert "no threshold" in measure.NOTE and "not read by any Detector" in measure.NOTE


# ---------------------------------------------------------------- the evaluation step


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    for name in ("data/pattern_analysis/rules_v1.json", "data/simulated/plans/simulation_plan_v1.json"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    fill_items(tmp_path)
    frozen_root(tmp_path)
    for name in (script.MODULE, script.SCRIPT):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    folder = tmp_path / EVALUATION_FOLDER
    _write_records(folder / "records.csv", [("w1", "t1", "a b"), ("w1", "t2", "a b c"), ("w2", "t1", "x"), ("w2", "t2", "y")])
    (folder / "ground_truth.csv").write_text("worker_id,pattern_id\nw1,W1\nw2,B0\n", encoding="utf-8")
    monkeypatch.setattr(script, "check_generated_group", lambda root: None)
    return tmp_path


def _steps(root: Path, *steps: str) -> None:
    for step in steps:
        output = root / "results/pattern_analysis" / f"stand_in_{step}.json"
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(f'{{"step": "{step}"}}\n'.encode("utf-8"))
        append_evaluation_line(root, step, [output])


def _lines(root: Path) -> list[dict[str, object]]:
    path = root / EVALUATION_RECORD
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_the_step_writes_the_result_and_records_it_with_the_code_that_made_it(root: Path) -> None:
    _steps(root, "predict", "join")
    assert script.main(["--root", str(root)]) == 0
    line = _lines(root)[-1]
    assert line["step"] == "reason_similarity" and len(_lines(root)) == 3
    outputs = line["outputs"]
    assert set(outputs) == {script.OUTPUT.as_posix(), script.MODULE.as_posix(), script.SCRIPT.as_posix()}
    for name, digest in outputs.items():
        assert sha256_file(root / name) == digest
    result = json.loads((root / script.OUTPUT).read_text(encoding="utf-8"))
    assert result["patterns"]["W1"]["mean_of_worker_means"] == pytest.approx(2 / 3, abs=1e-6)
    assert result["patterns"]["B0"]["mean_of_worker_means"] == 0.0
    assert set(result["inputs"]) == {p.as_posix() for p in script.INPUTS}
    check_evaluation_step(root)


def test_the_step_is_refused_before_join(root: Path) -> None:
    _steps(root, "predict")
    assert script.main(["--root", str(root)]) == 3
    assert not (root / script.OUTPUT).exists() and len(_lines(root)) == 1


def test_the_step_runs_once(root: Path) -> None:
    _steps(root, "predict", "join")
    assert script.main(["--root", str(root)]) == 0
    before = (root / EVALUATION_RECORD).read_bytes()
    assert script.main(["--root", str(root)]) == 3
    assert (root / EVALUATION_RECORD).read_bytes() == before


def test_a_result_file_without_its_line_is_refused(root: Path) -> None:
    _steps(root, "predict", "join")
    (root / script.OUTPUT).write_text("{}\n", encoding="utf-8")
    assert script.main(["--root", str(root)]) == 3
    assert len(_lines(root)) == 2


def test_the_step_is_refused_when_the_stored_code_is_not_the_running_code(root: Path) -> None:
    _steps(root, "predict", "join")
    (root / script.MODULE).write_text("# another version\n", encoding="utf-8")
    assert script.main(["--root", str(root)]) == 3
    assert not (root / script.OUTPUT).exists() and len(_lines(root)) == 2


def test_the_step_is_refused_when_the_generated_group_is_not_the_simulator_output(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _steps(root, "predict", "join")

    def differs(root: Path) -> None:
        raise script.EvaluationInputError("changed: records.csv")

    monkeypatch.setattr(script, "check_generated_group", differs)
    assert script.main(["--root", str(root)]) == 3
    assert not (root / script.OUTPUT).exists()


def test_a_later_change_to_the_recorded_code_breaks_the_chain(root: Path) -> None:
    _steps(root, "predict", "join")
    assert script.main(["--root", str(root)]) == 0
    (root / script.MODULE).write_text("# edited after the step\n", encoding="utf-8")
    with pytest.raises(FreezeError, match="reason_similarity.py"):
        check_evaluation_step(root)


def test_no_detector_or_frozen_code_imports_the_measure() -> None:
    for folder in ("src/annotation_autopsy/patterns", "src/annotation_autopsy/simulation", "src/annotation_autopsy/activity"):
        for path in (ROOT / folder).rglob("*.py"):
            assert "reason_similarity" not in path.read_text(encoding="utf-8"), path
