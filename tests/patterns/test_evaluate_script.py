"""The evaluation steps of ``scripts/evaluate_patterns.py`` (pattern-analysis task 5.12; R5.4, R6.9, R7.3)."""
from __future__ import annotations

import csv
import json
import shutil
from pathlib import Path

import pytest

import evaluate_patterns as script
from annotation_autopsy.patterns.detectors import PREDICTION_FIELDS, read_simulated_workers
from annotation_autopsy.patterns.evaluate import read_evaluation_blocks
from annotation_autopsy.patterns.freeze import EVALUATION_RECORD, FREEZE_RECORD, FreezeError, sha256_file
from annotation_autopsy.patterns.real_data import RealData
from annotation_autopsy.simulation.generate import write_group
from tests.support.study_freeze import fill_items, frozen_root
from tests.support.study_sim import full_group, plan

ROOT = Path(__file__).resolve().parents[2]
COPIED = ("data/pattern_analysis/rules_v1.json", "data/simulated/plans/simulation_plan_v1.json")


def _frozen(root: Path, generate: bool = True) -> Path:
    for name in COPIED:
        (root / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, root / name)
    fill_items(root)
    frozen_root(root)
    if generate:
        write_group(plan(), full_group("evaluation"), root)
    return root


@pytest.fixture(scope="module")
def template(tmp_path_factory: pytest.TempPathFactory) -> Path:
    return _frozen(tmp_path_factory.mktemp("template") / "root")


@pytest.fixture
def root(template: Path, tmp_path: Path) -> Path:
    copy = tmp_path / "root"
    shutil.copytree(template, copy)
    return copy


def _lines(root: Path) -> list[dict[str, object]]:
    path = root / EVALUATION_RECORD
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def _run(root: Path, *args: str) -> int:
    return script.main([*args, "--root", str(root)])


# ---------------------------------------------------------------- predict


def test_predict_writes_no_ground_truth_value_and_records_its_inputs(root: Path) -> None:
    freeze_before = (root / FREEZE_RECORD).read_bytes()
    assert _run(root, "predict") == 0
    with (root / script.PREDICTIONS).open(encoding="utf-8", newline="") as handle:
        rows = list(csv.reader(handle))
    assert tuple(rows[0]) == PREDICTION_FIELDS
    (line,) = _lines(root)
    assert line["step"] == "predict"
    folder = "data/simulated/generated/evaluation/"
    assert set(line["outputs"]) == {"data/pattern_analysis/predictions_evaluation.csv", *(folder + n for n in script.GENERATED_FILES)}
    assert line["outputs"]["data/pattern_analysis/predictions_evaluation.csv"] == sha256_file(root / script.PREDICTIONS)
    assert (root / FREEZE_RECORD).read_bytes() == freeze_before


def test_predictions_do_not_depend_on_the_ground_truth(template: Path) -> None:
    from annotation_autopsy.patterns.detectors import detect_all, write_predictions
    from annotation_autopsy.patterns.rules import as_definitions, read_rules

    folder = template / script.EVALUATION_FOLDER
    definitions = as_definitions(read_rules(template / "data/pattern_analysis/rules_v1.json"))
    first = detect_all(read_simulated_workers(folder), definitions, plan().common)
    saved = (folder / "ground_truth.csv").read_bytes()
    try:
        (folder / "ground_truth.csv").unlink()
        second = detect_all(read_simulated_workers(folder), definitions, plan().common)
    finally:
        (folder / "ground_truth.csv").write_bytes(saved)
    assert first == second


def test_predict_runs_once_and_needs_the_generated_group(root: Path, tmp_path: Path) -> None:
    assert _run(root, "predict") == 0
    assert _run(root, "predict") == 3
    assert len(_lines(root)) == 1
    empty = _frozen(tmp_path / "empty", generate=False)
    assert _run(empty, "predict") == 3


@pytest.mark.parametrize("name", script.GENERATED_FILES)
def test_predict_refuses_an_input_edited_before_prediction(root: Path, name: str, capsys: pytest.CaptureFixture[str]) -> None:
    path = root / script.EVALUATION_FOLDER / name
    path.write_bytes(path.read_bytes().replace(b",", b";", 1))
    assert _run(root, "predict") == 3
    assert f"changed: data/simulated/generated/evaluation/{name}" in capsys.readouterr().err
    assert not (root / script.PREDICTIONS).exists() and _lines(root) == []


def test_predict_refuses_an_extra_file_in_the_group(root: Path) -> None:
    (root / script.EVALUATION_FOLDER / "notes.csv").write_bytes(b"x\n")
    assert _run(root, "predict") == 3


def test_predict_refuses_a_group_from_another_plan_run(root: Path) -> None:
    write_group(plan(), full_group("evaluation").__class__(group="evaluation", workers=full_group("evaluation").workers[:10]), root)
    assert _run(root, "predict") == 3


def test_predict_names_a_changed_frozen_item(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (root / "requirements-lock.txt").write_bytes(b"changed\n")
    assert _run(root, "predict") == 3
    assert "changed: requirements-lock.txt" in capsys.readouterr().err
    assert not (root / script.PREDICTIONS).exists() and _lines(root) == []


# ---------------------------------------------------------------- join


def test_join_needs_the_predict_line(root: Path) -> None:
    assert _run(root, "join") == 3
    assert not (root / "results/pattern_analysis/simulated_evaluation.json").exists()
    with pytest.raises(FreezeError, match="not recorded"):
        read_evaluation_blocks(root)


def test_join_refuses_changed_predictions(root: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(root, "predict") == 0
    path = root / script.PREDICTIONS
    path.write_bytes(path.read_bytes().replace(b"does_not_fire", b"fires", 1))
    assert _run(root, "join") == 3
    assert "changed: data/pattern_analysis/predictions_evaluation.csv" in capsys.readouterr().err
    assert not (root / "results/pattern_analysis/simulated_evaluation.json").exists()


def test_join_refuses_a_changed_ground_truth_after_predict(root: Path) -> None:
    assert _run(root, "predict") == 0
    path = root / script.EVALUATION_FOLDER / "ground_truth.csv"
    path.write_bytes(path.read_bytes() + b"\n")
    assert _run(root, "join") == 3


def test_join_writes_the_block_report_and_keeps_the_freeze(root: Path) -> None:
    freeze_before = (root / FREEZE_RECORD).read_bytes()
    assert _run(root, "predict") == 0
    assert _run(root, "join") == 0
    report = json.loads((root / "results/pattern_analysis/simulated_evaluation.json").read_text(encoding="utf-8"))
    assert report["group"] == "evaluation" and "not real-world detection rates" in report["note"]
    assert set(report["detectors"]) >= {"T1", "L1", "W1", "A1"}
    assert "SIM-" not in json.dumps(report)
    assert [line["step"] for line in _lines(root)] == ["predict", "join"]
    assert (root / FREEZE_RECORD).read_bytes() == freeze_before
    assert _run(root, "join") == 3


# ---------------------------------------------------------------- real


def _fake_loader(root: Path, seen: list[str]):  # noqa: ANN202
    workers = read_simulated_workers(root / script.EVALUATION_FOLDER)

    def load(path: Path, group: str = "development") -> RealData:
        seen.append(group)
        return RealData("goemotions", views={"label": workers})

    return load


def _after_join(root: Path) -> None:
    assert _run(root, "predict") == 0
    assert _run(root, "join") == 0


@pytest.mark.parametrize("done", [[], ["predict"]])
def test_real_is_refused_before_the_join_and_runs_after_it(root: Path, monkeypatch: pytest.MonkeyPatch,
                                                           capsys: pytest.CaptureFixture[str], done: list[str]) -> None:
    monkeypatch.setitem(script.LOADERS, "goemotions", _fake_loader(root, []))
    for step in done:
        assert _run(root, step) == 0
    assert _run(root, "real", "goemotions") == 3
    assert "run 'join' first" in capsys.readouterr().err
    assert not (root / "results/pattern_analysis/real_goemotions_evaluation.json").exists()
    assert [line["step"] for line in _lines(root)] == done
    if done:
        assert _run(root, "join") == 0
        assert _run(root, "real", "goemotions") == 0
        assert [line["step"] for line in _lines(root)] == ["predict", "join", "real_goemotions"]


def test_real_evaluates_the_evaluation_group_once(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []
    monkeypatch.setitem(script.LOADERS, "goemotions", _fake_loader(root, seen))
    _after_join(root)
    freeze_before = (root / FREEZE_RECORD).read_bytes()
    assert _run(root, "real", "goemotions") == 0
    assert seen == ["evaluation"]
    out = root / "results/pattern_analysis/real_goemotions_evaluation.json"
    document = json.loads(out.read_text(encoding="utf-8"))
    assert set(document["evaluation"]["counts"]["all"]) == {"L1"}
    assert "SIM-" not in out.read_text(encoding="utf-8")
    assert _lines(root)[-1] == {**_lines(root)[-1], "step": "real_goemotions", "outputs": {out.relative_to(root).as_posix(): sha256_file(out)}}
    assert (root / FREEZE_RECORD).read_bytes() == freeze_before
    assert _run(root, "real", "goemotions") == 3


def test_real_does_not_touch_the_frozen_development_file(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(script.LOADERS, "goemotions", _fake_loader(root, []))
    _after_join(root)
    before = (root / "results/pattern_analysis/real_goemotions.json").read_bytes()
    assert _run(root, "real", "goemotions") == 0
    assert (root / "results/pattern_analysis/real_goemotions.json").read_bytes() == before


@pytest.mark.parametrize("argv", [["real"], ["predict", "dices350"], ["real", "privacyalign"], ["score"]])
def test_bad_arguments_exit_2(root: Path, argv: list[str]) -> None:
    assert _run(root, *argv) == 2
