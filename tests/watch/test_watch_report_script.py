"""Stage 6 task 9: the report script's salt handling and offline boundary (made-up salts only)."""

from __future__ import annotations

import socket
from pathlib import Path

import pytest

import watch_report as script
from annotation_autopsy.watch import report as report_module
from tests.fixtures.watch_stage5 import review_for, write_stage5

SALT = "made-up-test-salt-SSSSSSSSSSSSSSSSSSSSSSSSSSSS"


@pytest.fixture
def stage5(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = write_stage5(tmp_path / "repo")
    real = report_module.generate
    monkeypatch.setattr(script, "generate", lambda r, refs: real(r, refs, review=review_for(r)))
    monkeypatch.delenv(script.ENV_NAME, raising=False)
    return root


def salt_file(tmp_path: Path, value: str = SALT) -> Path:
    path = tmp_path / "private" / "watch_salt.txt"
    path.parent.mkdir(exist_ok=True)
    path.write_text(value + "\n")
    return path


def test_generator_refuses_without_a_salt_and_writes_nothing(stage5: Path, capsys: pytest.CaptureFixture) -> None:
    assert script.main(["--root", str(stage5)]) == 3
    assert not (stage5 / "results" / "watch_report").exists() and "REFUSED" in capsys.readouterr().err


def test_generator_refuses_a_short_salt(stage5: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert script.main(["--root", str(stage5), "--salt-file", str(salt_file(tmp_path, "short-salt"))]) == 3
    err = capsys.readouterr().err
    assert "short-salt" not in err and not (stage5 / "results" / "watch_report").exists()


def test_salt_file_inside_the_repository_is_refused(stage5: Path) -> None:
    inside = stage5 / "salt.txt"
    inside.write_text(SALT)
    assert script.main(["--root", str(stage5), "--salt-file", str(inside)]) == 3
    assert not (stage5 / "results" / "watch_report").exists()


def test_salt_from_environment_variable_is_accepted(stage5: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(script.ENV_NAME, SALT)
    assert script.main(["--root", str(stage5)]) == 0
    assert (stage5 / "results" / "watch_report" / "watch_report.json").is_file()


def test_salt_value_never_appears_in_output_logs_or_errors(stage5: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert script.main(["--root", str(stage5), "--salt-file", str(salt_file(tmp_path))]) == 0
    captured = capsys.readouterr()
    assert SALT not in captured.out + captured.err
    for path in (stage5 / "results" / "watch_report").iterdir():
        assert SALT not in path.read_text(encoding="utf-8")


def test_command_runs_offline(stage5: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def refuse(*args, **kwargs):  # noqa: ANN002, ANN003, ANN202
        raise AssertionError("network used")
    monkeypatch.setattr(socket, "socket", refuse)
    monkeypatch.setattr(socket, "create_connection", refuse)
    assert script.main(["--root", str(stage5), "--salt-file", str(salt_file(tmp_path))]) == 0


def test_outputs_stay_in_watch_report(stage5: Path, tmp_path: Path) -> None:
    before = set(stage5.rglob("*"))
    assert script.main(["--root", str(stage5), "--salt-file", str(salt_file(tmp_path))]) == 0
    out = stage5 / "results" / "watch_report"
    assert all(p == out or out in p.parents for p in set(stage5.rglob("*")) - before)


def test_failed_check_writes_nothing_and_echoes_no_value(stage5: Path, tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    (stage5 / "data" / "pattern_analysis" / "predictions_evaluation.csv").write_text("synworker000,secret\n")
    assert script.main(["--root", str(stage5), "--salt-file", str(salt_file(tmp_path))]) == 2
    err = capsys.readouterr().err
    assert "synworker000" not in err and "secret" not in err and not (stage5 / "results" / "watch_report").exists()
