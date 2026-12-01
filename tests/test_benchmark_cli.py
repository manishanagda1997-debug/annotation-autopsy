"""Unit tests for tools/cli.py and tools/outputfolder.py (task 5.3; Req 3.1 to 3.7)."""
from __future__ import annotations

import argparse
from collections.abc import Sequence
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.tools import cli
from annotation_autopsy.benchmark.tools.layout import LayoutName
from annotation_autopsy.benchmark.tools.output import BenchmarkError
from annotation_autopsy.benchmark.tools.outputfolder import OutputFolder
from annotation_autopsy.benchmark.vocab import CheckName, FileLabel, MsgId

MARKER = "GOLDMARKER"
CASE_INPUT = LayoutName.fixed("case_input.json")


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="tool")
    cli.add_output_args(parser)
    return parser


def _writer_main(argv: Sequence[str] | None) -> int:
    folder = OutputFolder.open(_parser().parse_args(argv))
    folder.write(CASE_INPUT, b"{}\n")
    return 0


def _tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*")}


def test_a_missing_output_folder_argument_exits_2_and_writes_nothing(tmp_path: Path, capsys: pytest.CaptureFixture[str],
                                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)
    assert cli.run(_writer_main, []) == 2
    assert "--output-folder" in capsys.readouterr().err
    assert _tree(tmp_path) == set()


def test_a_missing_folder_needs_the_create_flag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    target = tmp_path / "out"
    assert cli.run(_writer_main, ["--output-folder", str(target)]) == 2
    assert "--create-output-folder" in capsys.readouterr().err and not target.exists()
    assert cli.run(_writer_main, ["--output-folder", str(target), "--create-output-folder"]) == 0
    assert (target / "case_input.json").read_bytes() == b"{}\n"


def test_an_existing_file_needs_the_overwrite_flag(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (tmp_path / "case_input.json").write_bytes(b"old\n")
    assert cli.run(_writer_main, ["--output-folder", str(tmp_path)]) == 2
    assert "case_input.json already exists" in capsys.readouterr().err
    assert (tmp_path / "case_input.json").read_bytes() == b"old\n"
    assert cli.run(_writer_main, ["--output-folder", str(tmp_path), "--overwrite"]) == 0
    assert (tmp_path / "case_input.json").read_bytes() == b"{}\n"


def test_a_file_in_place_of_the_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "out").write_bytes(b"")
    assert cli.run(_writer_main, ["--output-folder", str(tmp_path / "out"), "--create-output-folder"]) == 2


def test_write_takes_a_layout_name_only(tmp_path: Path) -> None:
    folder = OutputFolder(tmp_path, overwrite=True)
    for bad in ("case_input.json", "../x.json", Path("case_input.json")):
        with pytest.raises(TypeError):
            folder.write(bad, b"")  # type: ignore[arg-type]
    assert _tree(tmp_path) == set()


def test_a_link_in_place_of_the_target_is_refused(tmp_path: Path) -> None:
    outside = tmp_path / "outside.json"
    outside.write_bytes(b"keep\n")
    folder = tmp_path / "out"
    folder.mkdir()
    try:
        (folder / "case_input.json").symlink_to(outside)
    except OSError:
        pytest.skip("symlink not permitted on this machine")
    with pytest.raises(BenchmarkError):
        OutputFolder(folder, overwrite=True).write(CASE_INPUT, b"new\n")
    assert outside.read_bytes() == b"keep\n"


def test_run_reports_a_benchmark_error_with_its_code(capsys: pytest.CaptureFixture[str]) -> None:
    def refuse(argv: Sequence[str] | None) -> int:
        raise BenchmarkError(MsgId.LOCK_REFUSED, reason=CheckName("lock_missing"), file=FileLabel("lock_record.r1.json"))

    assert cli.run(refuse, []) == 3
    assert capsys.readouterr().err == "lock refused, lock_missing: lock_record.r1.json\n"


def test_run_shows_only_the_class_name_of_an_unexpected_error(capsys: pytest.CaptureFixture[str]) -> None:
    def crash(argv: Sequence[str] | None) -> int:
        raise RuntimeError(MARKER)

    assert cli.run(crash, []) == 70
    captured = capsys.readouterr()
    assert captured.err == "internal error: RuntimeError\n" and MARKER not in captured.out


def test_run_installs_the_excepthook() -> None:
    import sys

    from annotation_autopsy.benchmark.tools.output import excepthook

    cli.run(lambda argv: 0, [])
    assert sys.excepthook is excepthook


def test_the_output_arguments_have_no_default() -> None:
    actions = {a.dest: a for a in _parser()._actions}
    assert actions["output_folder"].required and actions["output_folder"].default is None
    assert actions["create_output_folder"].default is False and actions["overwrite"].default is False
