"""Function hygiene and execution-coverage check (study task 22.8, R17.5).

Runs the complete test suite once under ``coverage`` (``.coveragerc``: one context per test
function) and checks every concrete function of the in-scope modules: annotated, at most
``MAX_FUNCTION_STATEMENTS`` statements, and at least one executable body line recorded inside a test
function. It prints every offending function as module path, qualified name and line, and writes no
report file. Exit codes: 0 pass; 1 at least one function is uncovered, unannotated or too large (or
a listed path is absent with --final); 2 ``coverage`` is not installed; 3 the test suite failed.

Usage: python scripts/check_function_coverage.py [--final]
"""
from __future__ import annotations

import argparse
import configparser
import subprocess
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

REPO_ROOT: Path = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tests.study.test_function_hygiene import MAX_FUNCTION_STATEMENTS  # noqa: E402
from tests.support.function_coverage import (  # noqa: E402
    COVERAGE_EXCLUSIONS,
    IN_SCOPE_PATHS,
    FunctionInfo,
    coverage_problems,
    enumerate_functions,
    excluded_functions,
    in_scope_files,
    too_large,
    unannotated,
)

EXIT_OK, EXIT_FAILED, EXIT_NO_COVERAGE, EXIT_SUITE_FAILED = 0, 1, 2, 3


def _functions(root: Path, files: Sequence[Path]) -> list[FunctionInfo]:
    found: list[FunctionInfo] = []
    for path in files:
        found.extend(enumerate_functions(path.read_text(encoding="utf-8"), path.relative_to(root).as_posix()))
    return found


def _data_file(root: Path, rcfile: Path) -> Path:
    parser = configparser.ConfigParser()
    parser.read(rcfile, encoding="utf-8")
    return root / parser.get("run", "data_file", fallback=".coverage")


def _run_suite(root: Path, rcfile: Path) -> bool:
    _data_file(root, rcfile).parent.mkdir(parents=True, exist_ok=True)
    command = [sys.executable, "-m", "coverage", "run", f"--rcfile={rcfile}", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    return subprocess.run(command, cwd=root, check=False).returncode == 0


def _line_sets(root: Path, rcfile: Path, files: Sequence[Path]) -> tuple[dict[str, frozenset[int]], dict[str, frozenset[int]]]:
    import coverage

    cov = coverage.Coverage(config_file=str(rcfile), data_file=str(_data_file(root, rcfile)))
    cov.load()
    data = cov.get_data()
    executable: dict[str, frozenset[int]] = {}
    tested: dict[str, frozenset[int]] = {}
    for path in files:
        module = path.relative_to(root).as_posix()
        absolute = str(path.resolve())
        executable[module] = frozenset(cov.analysis2(absolute)[1])
        contexts = data.contexts_by_lineno(absolute) or {}
        tested[module] = frozenset(line for line, names in contexts.items() if any(names))
    return executable, tested


def main(
    argv: Sequence[str] | None = None,
    root: Path = REPO_ROOT,
    scope: Sequence[str] = IN_SCOPE_PATHS,
    exclusions: Mapping[str, str] = COVERAGE_EXCLUSIONS,
) -> int:
    parser = argparse.ArgumentParser(description="Function hygiene and execution-coverage check (R17.5).")
    parser.add_argument("--final", action="store_true", help="treat an absent in-scope path as a failure")
    args = parser.parse_args(argv)
    try:
        import coverage  # noqa: F401
    except ImportError:
        print("coverage is not installed: approval A22 is pending or declined", file=sys.stderr)
        return EXIT_NO_COVERAGE
    files, absent = in_scope_files(root, scope)
    for path in absent:
        print(f"absent: {path}")
    functions = _functions(root, files)
    for name in excluded_functions(functions):
        print(f"excluded: {name}")
    for key, reason in sorted(exclusions.items()):
        print(f"exclusion entry: {key} ({reason})")
    rcfile = root / ".coveragerc"
    if not _run_suite(root, rcfile):
        print("the test suite failed, so the coverage result is not evaluated", file=sys.stderr)
        return EXIT_SUITE_FAILED
    executable, tested = _line_sets(root, rcfile, files)
    problems = [*unannotated(functions), *too_large(functions, MAX_FUNCTION_STATEMENTS)]
    problems += coverage_problems(functions, executable, tested, exclusions)
    if args.final:
        problems += [f"absent: {path}" for path in absent]
    for problem in problems:
        print(problem)
    return EXIT_FAILED if problems else EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
