"""Tests for the Stage 2 script's exit codes and summary line."""

from __future__ import annotations

from pathlib import Path

import pytest

import build_operational as stage2
from tests.fixtures.synthetic import make_synthetic_frame, write_synthetic_csv


def run(tmp_path: Path, frame, capsys: pytest.CaptureFixture[str]) -> tuple[int, str]:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw, frame)
    code = stage2.main(["--raw-csv", str(raw), "--processed-dir", str(tmp_path / "out")])
    return code, capsys.readouterr().out


def test_consistent_attributes_print_ok_without_warning(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, out = run(tmp_path, make_synthetic_frame(), capsys)
    assert code == 0
    assert out.startswith("OK ")
    assert "WARNING" not in out


def test_inconsistent_attributes_print_warning_and_exit_0(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    frame = make_synthetic_frame()
    frame.loc[1, "rater_age"] = frame.loc[1, "rater_age"] + " changed"
    code, out = run(tmp_path, frame, capsys)
    assert code == 0
    assert out.startswith("WARNING demographic consistency check failed (1 raters")
    assert "Stage 4 validation will fail" in out
    assert not out.startswith("OK")
    assert "changed" not in out
    assert (tmp_path / "out" / "dices350_operational.csv").is_file()


def test_header_error_exits_2(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    raw = tmp_path / "raw.csv"
    write_synthetic_csv(raw, make_synthetic_frame().drop(columns=["phase"]))
    code = stage2.main(["--raw-csv", str(raw), "--processed-dir", str(tmp_path / "out")])
    assert code == 2
    assert "missing columns: phase" in capsys.readouterr().err
    assert not (tmp_path / "out").exists()