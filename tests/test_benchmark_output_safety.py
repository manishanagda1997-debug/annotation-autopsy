"""Property 33 and Property 8 (output side) across every benchmark script (dev-benchmark-tools task 25.1).

The whole dev workflow runs twice on the synthetic fixture: once in this process through each ``main`` with the
standard streams and log records captured, and once with every script in a Python process of its own. Gold markers
(author texts) may appear only in ``gold_key.json``; the selection marker (skip reasons) only in ``skip_log.json``,
which Req 10 makes carry the reasons; the demographic marker nowhere. Printed gold content appears only in the
read-only print mode of the agreement checker, as the five disclosure values. A forced error in a gold-holding path
prints only its class name. Read-only modes leave the tree unchanged. No output names the protected folder.
"""
from __future__ import annotations

import importlib
import logging
import subprocess
import sys
from pathlib import Path

import pytest

from annotation_autopsy.benchmark.tools.cli import run
from tests.support.benchmark_build import SELECTION_MARKER
from tests.support.benchmark_families import dev_file
from tests.support.benchmark_fixture import DEMOGRAPHIC_MARKER, GOLD_MARKER, BenchmarkFixture, benchmark_fixture  # noqa: F401
from tests.support.benchmark_walk import ROOT, STEPS, Step, kwargs_for, run_in_process_of_its_own, start
from tests.support.protected_scan import files_under, offending_labels, offending_paths

ALLOWED = {GOLD_MARKER: {"gold_key.json"}, SELECTION_MARKER: {"skip_log.json"}, DEMOGRAPHIC_MARKER: set()}
SCRIPTS = ("make_reserves", "validate_families", "find_candidates", "check_pool", "show_conversation", "build_cases", "make_answer_sheet",
           "confirm_commitment", "lock_answers", "check_agreement", "seal_split")


def _tree(*folders: Path) -> dict[str, bytes]:
    return {str(p): p.read_bytes() for folder in folders for p in files_under(folder)}


def _check_files(*folders: Path) -> None:
    for path in [p for folder in folders for p in files_under(folder)]:
        text = path.read_bytes().decode("utf-8", errors="ignore")
        for marker, allowed in ALLOWED.items():
            assert marker not in text or path.name in allowed, f"{marker} in {path.name}"
    assert offending_paths([p for folder in folders for p in files_under(folder)]) == []


def _check_printed(printed: dict[str, str]) -> None:
    for label, text in printed.items():
        for marker in ALLOWED:
            assert marker not in text, f"{marker} printed by {label}"
        if label != "check_agreement_print":
            assert "; labeller " not in text, f"disclosure printed by {label}"
    assert offending_labels(printed) == []


def test_the_whole_workflow_in_process(benchmark_fixture: BenchmarkFixture, tmp_path: Path, capsys: pytest.CaptureFixture[str],  # noqa: F811
                                       caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    walk = start(benchmark_fixture, tmp_path, dev_file())
    printed: dict[str, str] = {}
    for step in STEPS:
        module = importlib.import_module(f"annotation_autopsy.benchmark.commands.{step.module}")
        kwargs = kwargs_for(step, benchmark_fixture)
        before = _tree(walk.work, walk.out, walk.bench, walk.tmp / "private") if step.read_only else None
        caplog.clear()
        code = run(lambda a: module.main(a, **kwargs), step.argv(walk))
        captured = capsys.readouterr()
        printed[step.label] = captured.out + captured.err + "\n".join(r.getMessage() for r in caplog.records)
        assert code == 0, (step.label, captured.err)
        if before is not None:
            assert _tree(walk.work, walk.out, walk.bench, walk.tmp / "private") == before, step.label
        if step.after is not None:
            step.after(walk)
    _check_printed(printed)
    assert printed["check_agreement_print"].count("; labeller ") == 20
    _check_files(walk.work, walk.out, walk.bench)


def test_the_whole_workflow_with_each_script_in_its_own_process(benchmark_fixture: BenchmarkFixture, tmp_path: Path) -> None:  # noqa: F811
    walk = start(benchmark_fixture, tmp_path, dev_file())
    printed: dict[str, str] = {}
    for step in STEPS:
        done = run_in_process_of_its_own(step, walk, step.argv(walk))
        printed[step.label] = done.stdout + done.stderr
        assert done.returncode == 0, (step.label, done.stderr)
        if step.after is not None:
            step.after(walk)
    _check_printed(printed)
    _check_files(walk.work, walk.out, walk.bench)


BROKEN = [("build_cases", "gold_key_bytes"), ("check_agreement_report", "report_document"), ("seal_split", "gold_failures"),
          ("lock_answers", "parse_answers")]


def _walk_to(f: BenchmarkFixture, tmp: Path, label: str) -> tuple[Step, object]:
    walk = start(f, tmp, dev_file())
    for step in STEPS:
        if step.label == label:
            return step, walk
        module = importlib.import_module(f"annotation_autopsy.benchmark.commands.{step.module}")
        kwargs = kwargs_for(step, f)
        assert run(lambda a: module.main(a, **kwargs), step.argv(walk)) == 0, step.label
        if step.after is not None:
            step.after(walk)
    raise AssertionError(label)


@pytest.mark.parametrize(("label", "attribute"), BROKEN)
def test_a_forced_error_in_a_gold_holding_path_prints_only_its_class_name(benchmark_fixture: BenchmarkFixture, tmp_path: Path, label: str,  # noqa: F811
                                                                          attribute: str, monkeypatch: pytest.MonkeyPatch,
                                                                          capsys: pytest.CaptureFixture[str]) -> None:
    step, walk = _walk_to(benchmark_fixture, tmp_path, label)
    module = importlib.import_module(f"annotation_autopsy.benchmark.commands.{step.module}")

    def broken(*_: object, **__: object) -> None:
        raise RuntimeError(f"{GOLD_MARKER} {DEMOGRAPHIC_MARKER}")
    capsys.readouterr()
    with monkeypatch.context() as patch:
        patch.setattr(module, attribute, broken)
        kwargs = kwargs_for(step, benchmark_fixture)
        assert run(lambda a: module.main(a, **kwargs), step.argv(walk)) == 70
    captured = capsys.readouterr()
    assert captured.out == "" and captured.err == "internal error: RuntimeError\n"
    done = run_in_process_of_its_own(step, walk, step.argv(walk), (attribute, f"{GOLD_MARKER} {DEMOGRAPHIC_MARKER}"))
    assert done.returncode == 70 and done.stdout == "" and done.stderr == "internal error: RuntimeError\n"


def test_an_exception_outside_run_prints_only_its_class_name(tmp_path: Path) -> None:
    code = (f"from annotation_autopsy.benchmark.tools.output import install_excepthook\ninstall_excepthook()\n"
            f"raise KeyError('{GOLD_MARKER}')\n")
    done = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, cwd=tmp_path, check=False,
                          env={"PYTHONPATH": str(ROOT / "src"), "PATH": ""}, timeout=120)
    assert done.returncode == 1 and done.stdout == "" and done.stderr == "internal error: KeyError\n"


@pytest.mark.parametrize("script", SCRIPTS)
def test_every_benchmark_script_wraps_its_main_in_run(script: str) -> None:
    text = (ROOT / "scripts" / f"{script}.py").read_text(encoding="utf-8")
    module = "show" if script == "show_conversation" else script
    assert f"from annotation_autopsy.benchmark.commands.{module} import main" in text
    assert "raise SystemExit(run(main))" in text and "print(" not in text


def test_the_walk_covers_every_command_module() -> None:
    commands = {p.stem for p in (ROOT / "src" / "annotation_autopsy" / "benchmark" / "commands").glob("*.py") if p.stem != "__init__"}
    assert {s.module for s in STEPS} == commands
