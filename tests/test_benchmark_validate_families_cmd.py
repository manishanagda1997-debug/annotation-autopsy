"""The ``validate_families.py`` command (dev-benchmark-tools task 11.4; Req 2.13, 2.14, 3.1, 3.2, 21.6)."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.commands.validate_families import main
from annotation_autopsy.benchmark.plan.families import family_file_bytes
from annotation_autopsy.benchmark.tools.cli import run
from tests.support.benchmark_families import dev_file, heldout_file

ROOT = Path(__file__).resolve().parents[1]


def _write(tmp: Path, name: str, data: bytes) -> Path:
    path = tmp / name
    path.write_bytes(data)
    return path


def test_a_valid_file_passes_and_reports_counts(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    family = _write(tmp_path, "families_dev.json", family_file_bytes(dev_file()))
    out = tmp_path / "out"
    assert run(main, ["--family-file", str(family), "--output-folder", str(out), "--create-output-folder"]) == 0
    printed = capsys.readouterr().out
    assert "dev supported: 2 families, 5 planned cases" in printed and "family_report.json: pass" in printed
    report = json.loads((out / "family_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "pass" and report["counts"]["contradicted"] == {"families": 2, "planned_cases": 5}


def test_both_files_together_pass(tmp_path: Path) -> None:
    dev = _write(tmp_path, "families_dev.json", family_file_bytes(dev_file()))
    held = _write(tmp_path, "families_heldout.json", family_file_bytes(heldout_file()))
    assert run(main, ["--family-file", str(dev), "--other-family-file", str(held), "--output-folder", str(tmp_path)]) == 0


def test_violations_exit_1_and_name_family_and_section(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    ff = dev_file()
    broken = ff.model_copy(update={"families": (ff.families[0].model_copy(update={"deciding_rules": ("2.2",)}), *ff.families[1:])})
    family = _write(tmp_path, "families_dev.json", family_file_bytes(broken))
    assert run(main, ["--family-file", str(family), "--output-folder", str(tmp_path)]) == 1
    err = capsys.readouterr().err
    assert "dev_s1: breaks protocol section 5 (deciding_entry_not_in_pool)" in err
    report = json.loads((tmp_path / "family_report.json").read_text(encoding="utf-8"))
    assert report["status"] == "fail" and report["violations"][0]["family_id"] == "dev_s1"


def test_without_an_output_folder_it_exits_2_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    family = _write(tmp_path, "families_dev.json", family_file_bytes(dev_file()))
    assert run(main, ["--family-file", str(family)]) == 2
    assert "--output-folder" in capsys.readouterr().err
    assert sorted(p.name for p in tmp_path.iterdir()) == ["families_dev.json"]


def test_a_missing_family_file_is_named(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert run(main, ["--family-file", str(tmp_path / "nope.json"), "--output-folder", str(tmp_path)]) == 2
    assert "input file not found: nope.json" in capsys.readouterr().err


def test_the_script_runs_in_its_own_process(tmp_path: Path) -> None:
    family = _write(tmp_path, "families_dev.json", family_file_bytes(dev_file()))
    done = subprocess.run([sys.executable, str(ROOT / "scripts" / "validate_families.py"), "--family-file", str(family),
                           "--output-folder", str(tmp_path / "out"), "--create-output-folder"],
                          capture_output=True, text=True, cwd=tmp_path, env={**os.environ, "PYTHONPATH": ""})
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "out" / "family_report.json").is_file()
