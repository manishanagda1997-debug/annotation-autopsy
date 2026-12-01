"""The fairness script's evaluation steps (pattern-analysis tasks 5.10 and 5.13; R8.9, R8.11, R7.3)."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

import fairness_check as script
from annotation_autopsy.patterns.freeze import EVALUATION_RECORD, FREEZE_RECORD, append_evaluation_line, sha256_file
from tests.support.study_freeze import fill_items, frozen_root

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def root(tmp_path: Path) -> Path:
    for name in ("data/pattern_analysis/rules_v1.json", "data/simulated/plans/simulation_plan_v1.json"):
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(ROOT / name, tmp_path / name)
    fill_items(tmp_path)
    frozen_root(tmp_path)
    _earlier_steps(tmp_path)
    return tmp_path


def _earlier_steps(root: Path, skip: str | None = None) -> None:
    """One Evaluation_Record line per earlier evaluation step, with a stand-in output each."""
    for step in script.EVALUATION_STEPS:
        if step != skip:
            output = root / "results/pattern_analysis" / f"stand_in_{step}.json"
            output.parent.mkdir(parents=True, exist_ok=True)
            output.write_bytes(f'{{"step": "{step}"}}\n'.encode("utf-8"))
            append_evaluation_line(root, step, [output])


def _passing_reruns(monkeypatch: pytest.MonkeyPatch, root: Path, dices_bytes: bytes | None = None, mhs_code: int = 0) -> None:
    def rebuild(argv: list[str]) -> int:
        out = Path(argv[argv.index("--out-dir") + 1])
        (out / script.DICES_SPLIT.name).write_bytes(dices_bytes if dices_bytes is not None else (root / script.DICES_SPLIT).read_bytes())
        return 0

    monkeypatch.setattr(script.build_dices_split, "main", rebuild)
    monkeypatch.setattr(script.verify_study_generation, "main", lambda argv: mhs_code)


def _fake_data(monkeypatch: pytest.MonkeyPatch) -> None:
    workers = [f"W{i:03d}" for i in range(60)]

    def outcomes(root: Path, dataset: str):  # noqa: ANN202
        detectors = ["T1", "T2", "T3", "T5", "L1", "L3"] if dataset == "dices350" else ["L1"]
        made = {w: script.WorkerOutcome(20 if i % 7 else 3, {d: "fires" if i % 5 == 0 else "does_not_fire" for d in detectors})
                for i, w in enumerate(workers)}
        cohort_of = {w: "retained_104" if i < 45 else "removed_19" for i, w in enumerate(workers)}
        return made, script.RealData(dataset, cohort_of=cohort_of if dataset == "dices350" else None)

    def attributes(root: Path, dataset: str):  # noqa: ANN202
        columns = script.ATTRIBUTES[dataset]
        return {w: {c: ("a" if i % 2 else "b") for c in columns} for i, w in enumerate(workers[:50])}, {}

    monkeypatch.setattr(script, "outcomes", outcomes)
    monkeypatch.setattr(script, "read_attributes", attributes)


def _lines(root: Path) -> list[dict[str, object]]:
    path = root / EVALUATION_RECORD
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] if path.exists() else []


def test_verify_splits_records_one_line(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _passing_reruns(monkeypatch, root)
    assert script.main(["verify-splits", "--root", str(root)]) == 0
    line = _lines(root)[-1]
    assert line["step"] == "split_verification"
    assert set(line["outputs"]) == {script.DICES_SPLIT.as_posix(), *(p.as_posix() for p in script.MHS_SPLIT_FILES)}
    assert script.main(["verify-splits", "--root", str(root)]) == 3


@pytest.mark.parametrize(("dices_bytes", "mhs_code"), [(b"other\n", 0), (None, 4)])
def test_a_rerun_mismatch_records_nothing(root: Path, monkeypatch: pytest.MonkeyPatch, dices_bytes: bytes | None, mhs_code: int) -> None:
    _passing_reruns(monkeypatch, root, dices_bytes, mhs_code)
    before = len(_lines(root))
    assert script.main(["verify-splits", "--root", str(root)]) == 4
    assert len(_lines(root)) == before


def test_run_is_refused_before_the_reruns_are_recorded(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _fake_data(monkeypatch)
    assert script.main(["run", "--root", str(root)]) == 3
    assert not (root / script.RESULTS).exists()


def test_run_writes_both_files_and_appends_exactly_one_line(root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _passing_reruns(monkeypatch, root)
    _fake_data(monkeypatch)
    assert script.main(["verify-splits", "--root", str(root)]) == 0
    freeze_before = (root / FREEZE_RECORD).read_bytes()
    earlier = (root / EVALUATION_RECORD).read_text(encoding="utf-8").splitlines()
    assert script.main(["run", "--root", str(root)]) == 0
    lines = _lines(root)[-2:]
    assert len(_lines(root)) == len(script.EVALUATION_STEPS) + 2 and lines[1]["step"] == "fairness_check"
    results = {f"experiments/fairness_check/results/{d}.json" for d in script.DATASETS}
    assert set(lines[1]["outputs"]) == results
    assert all(lines[1]["outputs"][p] == sha256_file(root / p) for p in results)
    assert (root / FREEZE_RECORD).read_bytes() == freeze_before
    assert (root / EVALUATION_RECORD).read_text(encoding="utf-8").splitlines()[: len(earlier)] == earlier
    dices = json.loads((root / "experiments/fairness_check/results/dices350.json").read_text(encoding="utf-8"))
    assert {row["cohort"] for row in dices["rows"]} == {"retained_104", "all_123"}
    assert (root / script.PRIVATE / "dices350_group_key.json").is_file()
    assert script.main(["run", "--root", str(root)]) == 3
    assert len(_lines(root)) == len(script.EVALUATION_STEPS) + 2


def test_run_names_a_changed_frozen_item(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _passing_reruns(monkeypatch, root)
    _fake_data(monkeypatch)
    assert script.main(["verify-splits", "--root", str(root)]) == 0
    (root / "experiments/fairness_check/protocol.md").write_bytes(b"edited\n")
    assert script.main(["run", "--root", str(root)]) == 3
    assert "changed: experiments/fairness_check/protocol.md" in capsys.readouterr().err
    assert not (root / script.RESULTS).exists()


def test_run_refuses_a_changed_earlier_evaluation_line(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _passing_reruns(monkeypatch, root)
    _fake_data(monkeypatch)
    assert script.main(["verify-splits", "--root", str(root)]) == 0
    (root / "results/pattern_analysis/stand_in_join.json").write_bytes(b"changed\n")
    assert script.main(["run", "--root", str(root)]) == 3
    assert "(join): changed: results/pattern_analysis/stand_in_join.json" in capsys.readouterr().err


def test_no_freeze_record_means_no_step(tmp_path: Path) -> None:
    fill_items(tmp_path)
    assert script.main(["verify-splits", "--root", str(tmp_path)]) == 3
    assert script.main(["run", "--root", str(tmp_path)]) == 3


@pytest.mark.parametrize("missing", ["predict", "join", "real_crowdspeech"])
def test_verify_splits_waits_for_every_other_evaluation_step(tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
                                                             capsys: pytest.CaptureFixture[str], missing: str) -> None:
    fill_items(tmp_path)
    frozen_root(tmp_path)
    _earlier_steps(tmp_path, skip=missing)
    _passing_reruns(monkeypatch, tmp_path)
    assert script.main(["verify-splits", "--root", str(tmp_path)]) == 3
    assert f"not yet recorded: {missing}" in capsys.readouterr().err


def test_an_attribute_worker_without_pattern_data_stops_the_run(root: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    _passing_reruns(monkeypatch, root)
    _fake_data(monkeypatch)
    real_attributes = script.read_attributes

    def with_extra(path: Path, dataset: str):  # noqa: ANN202
        attributes, problems = real_attributes(path, dataset)
        return {**attributes, "synthetic-extra-worker": dict(next(iter(attributes.values())))}, problems

    monkeypatch.setattr(script, "read_attributes", with_extra)
    assert script.main(["verify-splits", "--root", str(root)]) == 0
    assert script.main(["run", "--root", str(root)]) == 2
    err = capsys.readouterr().err
    assert "1 workers of the attribute file have no pattern data" in err and "synthetic-extra-worker" not in err
    assert not (root / script.RESULTS).exists()
    assert "synthetic-extra-worker" in (root / script.PRIVATE / "dices350_workers_without_pattern_data.json").read_text(encoding="utf-8")
