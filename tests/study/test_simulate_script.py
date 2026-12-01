"""The ``simulate_workers.py`` script (study task 24.8, built in Stage 5 task 5.6; its representative run is task 5.7)."""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

import simulate_workers
from tests.support.study_freeze import frozen_root
from tests.support.study_sim import PLAN_FILE


def _root(tmp_path: Path, name: str, frozen: bool = False) -> Path:
    root = tmp_path / name
    (root / "data" / "simulated" / "plans").mkdir(parents=True)
    shutil.copy(PLAN_FILE, root / "data" / "simulated" / "plans" / PLAN_FILE.name)
    if frozen:
        frozen_root(root)
    return root


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def test_byte_identical_output_in_two_separate_folders(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    outputs = []
    for name in ("one", "two"):
        root = _root(tmp_path, name, frozen=True)
        before = _files(root)
        assert simulate_workers.main(["--group", "evaluation", "--root", str(root)]) == 0
        folder = root / "data" / "simulated" / "generated" / "evaluation"
        outputs.append({p.name: p.read_bytes() for p in sorted(folder.iterdir())})
        after = _files(root)
        assert {k: v for k, v in after.items() if k in before} == before
        assert all(k.startswith("data/simulated/generated/evaluation/") for k in set(after) - set(before))
    assert outputs[0] == outputs[1]
    out = capsys.readouterr().out
    assert "OK evaluation: 264 simulated workers" in out and "block | workers | with retry" in out


def test_representative_run_prints_the_estimate_and_the_retry_table(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _root(tmp_path, "rep")
    assert simulate_workers.main(["--representative", "--root", str(root)]) == 0
    out = capsys.readouterr().out
    assert out.count("47 simulated workers") == 1 and out.count("full-run estimate") == 1
    assert "peak memory" in out and out.count("workers with retries:") == 1
    assert not (root / "data" / "simulated" / "generated" / "evaluation").exists()


def test_the_evaluation_group_is_refused_before_the_freeze(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    root = _root(tmp_path, "early")
    assert simulate_workers.main(["--group", "evaluation", "--root", str(root)]) == 3
    assert "after the Stage 5 freeze" in capsys.readouterr().err
    assert not (root / "data" / "simulated" / "generated").exists()
    assert simulate_workers.main(["--group", "development", "--group", "evaluation", "--root", str(root)]) == 3
    assert not (root / "data" / "simulated" / "generated").exists()


def test_a_missing_plan_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert simulate_workers.main(["--root", str(tmp_path)]) == 2
    assert "ERROR" in capsys.readouterr().err
    assert not (tmp_path / "data").exists()


def test_a_bad_argument_exits_2() -> None:
    assert simulate_workers.main(["--group", "practice"]) == 2


def test_run_itself_refuses_before_generating_anything(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = _root(tmp_path, "direct")
    generated: list[str] = []
    monkeypatch.setattr(simulate_workers, "generate_group", lambda plan, group, per_block=None: generated.append(group))
    with pytest.raises(simulate_workers.BeforeFreezeError):
        simulate_workers.run(root, ["development", "evaluation"], representative=False)
    assert generated == [] and not (root / "data" / "simulated" / "generated").exists()
