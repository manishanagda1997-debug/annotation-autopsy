"""Function hygiene of the in-scope study modules (study task 22.8, R17.5).

(a) every function is annotated, (c) no function is too large, and the helpers behind the
execution-coverage check work on planted source and on a tiny project run once under ``coverage``.
The full coverage check itself runs as ``scripts/check_function_coverage.py``, not inside pytest.
"""
from __future__ import annotations

import subprocess
import sys
import textwrap
from pathlib import Path

import pytest

from tests.support.function_coverage import (
    IN_SCOPE_PATHS,
    FunctionInfo,
    coverage_problems,
    enumerate_functions,
    excluded_functions,
    in_scope_files,
    too_large,
    unannotated,
)

MAX_FUNCTION_STATEMENTS = 50  # a default; the requirement says only "small"

ROOT = Path(__file__).resolve().parents[2]


def _real_functions() -> list[FunctionInfo]:
    files, _ = in_scope_files(ROOT)
    found: list[FunctionInfo] = []
    for path in files:
        found.extend(enumerate_functions(path.read_text(encoding="utf-8"), path.relative_to(ROOT).as_posix()))
    return found


# ---------------------------------------------------------------- the real in-scope code


def test_every_in_scope_function_is_annotated() -> None:
    assert unannotated(_real_functions()) == []


def test_no_in_scope_function_is_too_large() -> None:
    assert too_large(_real_functions(), MAX_FUNCTION_STATEMENTS) == []


def test_absent_in_scope_paths_are_only_the_simulator_ones_before_it_is_built() -> None:
    _, absent = in_scope_files(ROOT)
    assert set(absent) <= {"src/annotation_autopsy/simulation", "scripts/simulate_workers.py", "scripts/simulate_video_test.py"}


# ---------------------------------------------------------------- planted source

PLANTED = textwrap.dedent(
    '''
    import abc
    from typing import Protocol, overload

    def plain(a: int) -> int:
        return a

    def missing_return(a: int):
        return a

    def missing_arg(a) -> int:
        return a

    def _private(*args: int, **kwargs: str) -> None:
        print(args, kwargs)

    def outer() -> int:
        def inner(x) -> int:
            return x
        return inner(1)

    class Thing:
        def method(self, x: int) -> int:
            return x

        @classmethod
        def build(cls) -> "Thing":
            return cls()

    class Base(abc.ABC):
        @abc.abstractmethod
        def run(self) -> None:
            raise NotImplementedError

    class Port(Protocol):
        def send(self, x: int) -> None: ...

    @overload
    def pick(x: int) -> int: ...
    @overload
    def pick(x: str) -> str: ...
    def pick(x):
        return x

    def doc_only() -> None:
        """Only a docstring."""

    def dots() -> None:
        ...

    def nothing() -> None:
        pass

    square = lambda v: v * v
    '''
)


def _by_name(functions: list[FunctionInfo]) -> dict[str, FunctionInfo]:
    return {f.qualname + ("" if f.excluded != "overload stub" else f"@{f.line}"): f for f in functions}


def test_enumerator_lists_functions_methods_private_and_nested_but_no_lambda() -> None:
    names = {f.qualname for f in enumerate_functions(PLANTED, "m.py")}
    assert {"plain", "_private", "outer", "outer.inner", "Thing.method", "Thing.build", "Base.run", "Port.send", "pick"} <= names
    assert "square" not in names and "<lambda>" not in names


def test_annotation_check_names_each_unannotated_function() -> None:
    labels = unannotated(enumerate_functions(PLANTED, "m.py"))
    assert {label.rsplit(":", 1)[0] for label in labels} == {"m.py::missing_return", "m.py::missing_arg", "m.py::outer.inner", "m.py::pick"}


def test_size_counts_nested_blocks_and_treats_a_nested_def_as_one_statement() -> None:
    body = "\n".join(f"    x{i} = {i}" for i in range(48))
    source = f"def big() -> None:\n{body}\n    if x0:\n        y = 1\n        z = 2\n    def inner() -> None:\n" + "\n".join(f"        w{i} = {i}" for i in range(80))
    functions = {f.qualname: f for f in enumerate_functions(source, "m.py")}
    assert functions["big"].statements == 48 + 3 + 1
    assert functions["big.inner"].statements == 80
    assert [label.split(":")[2] for label in too_large(functions.values(), MAX_FUNCTION_STATEMENTS)] == ["big", "big.inner"]


def test_exclusion_classes_are_detected_and_named() -> None:
    excluded = {f.qualname: f.excluded for f in enumerate_functions(PLANTED, "m.py") if f.excluded}
    assert excluded["Base.run"] == "abstract method"
    assert excluded["Port.send"] == "Protocol method declaration"
    assert excluded["doc_only"] == "no executable statement"
    assert excluded["dots"] == "no executable statement"
    assert excluded["nothing"] == "no executable statement"
    assert list(excluded.values()).count("overload stub") == 0 or "pick" in excluded
    assert all("(" in name for name in excluded_functions(enumerate_functions(PLANTED, "m.py")))


def test_outer_body_lines_leave_out_the_nested_body_but_keep_the_nested_def_line() -> None:
    functions = {f.qualname: f for f in enumerate_functions(PLANTED, "m.py")}
    outer, inner = functions["outer"], functions["outer.inner"]
    assert inner.line in outer.body_lines
    assert not (inner.body_lines & outer.body_lines)


def test_coverage_problems_on_plain_line_sets() -> None:
    functions = [f for f in enumerate_functions(PLANTED, "m.py") if f.qualname in ("plain", "_private")]
    plain, private = sorted(functions, key=lambda f: f.qualname != "plain")
    every = plain.body_lines | private.body_lines
    executable = {"m.py": frozenset(every)}
    problems = coverage_problems(functions, executable, {"m.py": plain.body_lines}, {})
    assert problems == [private.label]
    assert coverage_problems(functions, executable, {"m.py": frozenset()}, {"m.py::_private": "reason", "m.py::plain": ""}) == [
        "m.py::plain: exclusion has no reason",
        plain.label,
    ]
    stale = coverage_problems(functions, executable, {"m.py": frozenset(every)}, {"m.py::gone": "x", "m.py::plain": "x"})
    assert stale == ["m.py::gone: stale exclusion, the function does not exist", "m.py::plain: stale exclusion, the function is covered"]


def test_scope_lists_the_study_modules() -> None:
    assert "src/annotation_autopsy/ingest/study" in IN_SCOPE_PATHS
    assert "scripts/check_function_coverage.py" not in IN_SCOPE_PATHS


# ---------------------------------------------------------------- one tiny project under coverage

TINY_MODULE = textwrap.dedent(
    '''
    import abc
    from typing import Protocol

    def direct() -> int:
        return 1

    def via_helper() -> int:
        return 2

    def never_called() -> int:
        return 3

    def fixture_only() -> int:
        return 4

    def import_time() -> int:
        return 5

    def _private_uncovered() -> int:
        return 6

    def outer() -> int:
        def inner() -> int:
            return 7
        return 8

    def hidden() -> int:  # pragma: no cover
        return 9

    class Thing:
        def method(self) -> int:
            return 10

    class Base(abc.ABC):
        @abc.abstractmethod
        def run(self) -> None:
            raise NotImplementedError

    class Port(Protocol):
        def send(self) -> None: ...

    def doc_only() -> None:
        """Only a docstring."""

    square = lambda v: v * v

    VALUE = import_time()
    '''
)
TINY_TESTS = textwrap.dedent(
    '''
    import pytest
    import tiny

    @pytest.fixture
    def prepared() -> int:
        return tiny.fixture_only()

    def _helper() -> int:
        return tiny.via_helper()

    def test_calls(prepared: int) -> None:
        assert tiny.direct() == 1
        assert _helper() == 2
        assert tiny.outer() == 8
        assert tiny.Thing().method() == 10
    '''
)
RCFILE = "[run]\nbranch = False\ndynamic_context = test_function\ndata_file = .cov/data\nsource =\n    .\n"


def _tiny_project(folder: Path, tests: str = TINY_TESTS) -> Path:
    (folder / "tests").mkdir(parents=True)
    (folder / "tiny.py").write_text(TINY_MODULE, encoding="utf-8")
    (folder / "tests" / "test_tiny.py").write_text(tests, encoding="utf-8")
    (folder / "pytest.ini").write_text("[pytest]\npythonpath = .\ntestpaths = tests\n", encoding="utf-8")
    (folder / ".coveragerc").write_text(RCFILE, encoding="utf-8")
    return folder


@pytest.fixture(scope="module")
def measured(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, dict[str, frozenset[int]], dict[str, frozenset[int]]]:
    coverage = pytest.importorskip("coverage")
    root = _tiny_project(tmp_path_factory.mktemp("tiny"))
    (root / ".cov").mkdir()
    command = [sys.executable, "-m", "coverage", "run", "--rcfile=.coveragerc", "-m", "pytest", "-q", "-p", "no:cacheprovider"]
    assert subprocess.run(command, cwd=root, capture_output=True, check=False).returncode == 0
    cov = coverage.Coverage(config_file=str(root / ".coveragerc"), data_file=str(root / ".cov" / "data"))
    cov.load()
    path = str((root / "tiny.py").resolve())
    contexts = cov.get_data().contexts_by_lineno(path) or {}
    executable = {"tiny.py": frozenset(cov.analysis2(path)[1])}
    tested = {"tiny.py": frozenset(line for line, names in contexts.items() if any(names))}
    return root, executable, tested


def _tiny_functions(root: Path) -> list[FunctionInfo]:
    return enumerate_functions((root / "tiny.py").read_text(encoding="utf-8"), "tiny.py")


def test_tiny_project_names_exactly_the_uncovered_functions(measured: tuple[Path, dict[str, frozenset[int]], dict[str, frozenset[int]]]) -> None:
    root, executable, tested = measured
    problems = coverage_problems(_tiny_functions(root), executable, tested, {})
    names = {problem.split("::")[1].rsplit(":", 1)[0] for problem in problems}
    assert names == {"never_called", "fixture_only", "import_time", "_private_uncovered", "outer.inner", "hidden"}
    assert all(problem.startswith("tiny.py::") and problem.rsplit(":", 1)[1].isdigit() for problem in problems)


def test_tiny_project_exclusions(measured: tuple[Path, dict[str, frozenset[int]], dict[str, frozenset[int]]]) -> None:
    root, executable, tested = measured
    functions = _tiny_functions(root)
    excluded = {f.qualname for f in functions if f.excluded}
    assert excluded == {"Base.run", "Port.send", "doc_only"}
    problems = coverage_problems(functions, executable, tested, {"tiny.py::never_called": "", "tiny.py::gone": "x", "tiny.py::direct": "x"})
    assert "tiny.py::never_called: exclusion has no reason" in problems
    assert "tiny.py::gone: stale exclusion, the function does not exist" in problems
    assert "tiny.py::direct: stale exclusion, the function is covered" in problems


def _main_in(root: Path) -> int:
    import check_function_coverage

    return check_function_coverage.main([], root=root, scope=("tiny.py",), exclusions={})


def test_script_exit_codes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    pytest.importorskip("coverage")
    failing_scope = _tiny_project(tmp_path / "fails")
    assert _main_in(failing_scope) == 1
    covered = _tiny_project(tmp_path / "passes")
    (covered / "tiny.py").write_text("def direct() -> int:\n    return 1\n", encoding="utf-8")
    (covered / "tests" / "test_tiny.py").write_text("import tiny\n\ndef test_direct() -> None:\n    assert tiny.direct() == 1\n", encoding="utf-8")
    assert _main_in(covered) == 0
    broken = _tiny_project(tmp_path / "broken", tests="def test_fails() -> None:\n    assert False\n")
    assert _main_in(broken) == 3
    monkeypatch.setitem(sys.modules, "coverage", None)
    assert _main_in(covered) == 2
