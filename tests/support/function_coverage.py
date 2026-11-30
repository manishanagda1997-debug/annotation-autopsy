"""Pure helpers of the function hygiene check (study task 22.8, R17.5).

The helpers take source text and plain line sets. They never import ``coverage``; the script
``scripts/check_function_coverage.py`` reads the coverage data and passes plain values here.
"""
from __future__ import annotations

import ast
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

# The in-scope modules of R17.5. A listed path that does not exist yet is reported as absent.
IN_SCOPE_PATHS: tuple[str, ...] = (
    "src/annotation_autopsy/ingest/study",
    "src/annotation_autopsy/research/study_attributes.py",
    "src/annotation_autopsy/reference/dices_split.py",
    "src/annotation_autopsy/simulation",
    "scripts/pin_study.py",
    "scripts/fetch_study.py",
    "scripts/download_study.py",
    "scripts/load_study.py",
    "scripts/validate_study.py",
    "scripts/sample_study.py",
    "scripts/sample_study_workers.py",
    "scripts/split_study.py",
    "scripts/verify_study_generation.py",
    "scripts/build_dices_split.py",
    "scripts/simulate_workers.py",
    "scripts/simulate_video_test.py",
)

# Extra exclusions: "<module path>::<qualified name>" -> one-line reason. Empty by default.
COVERAGE_EXCLUSIONS: dict[str, str] = {}

FunctionNode = ast.FunctionDef | ast.AsyncFunctionDef


@dataclass(frozen=True)
class FunctionInfo:
    """One concrete function or method of a module."""

    module: str
    qualname: str
    line: int
    body_lines: frozenset[int]
    annotated: bool
    statements: int
    excluded: str | None

    @property
    def key(self) -> str:
        return f"{self.module}::{self.qualname}"

    @property
    def label(self) -> str:
        return f"{self.module}::{self.qualname}:{self.line}"


def in_scope_files(root: Path, scope: Sequence[str] = IN_SCOPE_PATHS) -> tuple[list[Path], list[str]]:
    """The ``.py`` files of the scope, and the listed paths that do not exist."""
    files: list[Path] = []
    absent: list[str] = []
    for entry in scope:
        path = root / entry
        if path.is_dir():
            files.extend(sorted(path.rglob("*.py")))
        elif path.is_file():
            files.append(path)
        else:
            absent.append(entry)
    return files, absent


def count_statements(body: Sequence[ast.stmt]) -> int:
    """Statements of a body, nested blocks included; a nested ``def`` or ``class`` counts as one."""
    total = 0
    for statement in body:
        total += 1
        if isinstance(statement, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for name in ("body", "orelse", "finalbody"):
            total += count_statements(getattr(statement, name, None) or [])
        for handler in getattr(statement, "handlers", None) or []:
            total += count_statements(handler.body)
        if isinstance(statement, ast.Match):
            for case in statement.cases:
                total += count_statements(case.body)
    return total


def _is_annotated(node: FunctionNode, is_method: bool) -> bool:
    arguments = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
    if is_method and arguments and arguments[0].arg in ("self", "cls"):
        arguments = arguments[1:]
    arguments.extend(a for a in (node.args.vararg, node.args.kwarg) if a is not None)
    return node.returns is not None and all(a.annotation is not None for a in arguments)


def _decorator_names(node: FunctionNode) -> set[str]:
    names: set[str] = set()
    for decorator in node.decorator_list:
        target = decorator.func if isinstance(decorator, ast.Call) else decorator
        if isinstance(target, ast.Name):
            names.add(target.id)
        elif isinstance(target, ast.Attribute):
            names.add(target.attr)
    return names


def _has_real_statement(node: FunctionNode) -> bool:
    for statement in node.body:
        if isinstance(statement, ast.Pass):
            continue
        if isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant):
            continue  # a docstring or a bare ``...``
        return True
    return False


def _is_protocol(node: ast.ClassDef) -> bool:
    for base in node.bases:
        target = base.value if isinstance(base, ast.Subscript) else base
        if isinstance(target, ast.Name) and target.id == "Protocol":
            return True
        if isinstance(target, ast.Attribute) and target.attr == "Protocol":
            return True
    return False


def _exclusion(node: FunctionNode, in_protocol: bool) -> str | None:
    decorators = _decorator_names(node)
    if "abstractmethod" in decorators:
        return "abstract method"
    if "overload" in decorators:
        return "overload stub"
    if in_protocol:
        return "Protocol method declaration"
    if not _has_real_statement(node):
        return "no executable statement"
    return None


def _body_lines(node: FunctionNode) -> frozenset[int]:
    """Lines from the first body statement to the end, without the bodies of nested functions."""
    lines = set(range(node.body[0].lineno, (node.end_lineno or node.body[-1].lineno) + 1))
    for child in ast.walk(node):
        if child is not node and isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
            lines -= set(range(child.body[0].lineno, (child.end_lineno or child.lineno) + 1))
    return frozenset(lines)


def enumerate_functions(source: str, module: str) -> list[FunctionInfo]:
    """Every concrete function and method of ``source``, nested and private ones included; no lambdas."""
    found: list[FunctionInfo] = []

    def visit(node: ast.AST, prefix: str, parent: ast.AST | None) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.ClassDef):
                visit(child, f"{prefix}{child.name}.", child)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                is_method = isinstance(parent, ast.ClassDef)
                in_protocol = is_method and _is_protocol(parent)  # type: ignore[arg-type]
                found.append(
                    FunctionInfo(
                        module=module,
                        qualname=f"{prefix}{child.name}",
                        line=child.lineno,
                        body_lines=_body_lines(child),
                        annotated=_is_annotated(child, is_method),
                        statements=count_statements(child.body),
                        excluded=_exclusion(child, in_protocol),
                    )
                )
                visit(child, f"{prefix}{child.name}.", child)
            else:
                visit(child, prefix, parent)

    visit(ast.parse(source), "", None)
    return found


def unannotated(functions: Iterable[FunctionInfo]) -> list[str]:
    return [f.label for f in functions if not f.annotated]


def too_large(functions: Iterable[FunctionInfo], limit: int) -> list[str]:
    return [f.label for f in functions if f.statements > limit]


def coverage_problems(
    functions: Sequence[FunctionInfo],
    executable: Mapping[str, frozenset[int]],
    tested: Mapping[str, frozenset[int]],
    exclusions: Mapping[str, str],
) -> list[str]:
    """Uncovered functions and bad exclusions.

    ``executable`` maps a module to its executable lines (coverage's statement analysis) and
    ``tested`` to the lines recorded in a non-empty test-function context.
    """
    problems: list[str] = []
    keys = {f.key for f in functions}
    for key, reason in sorted(exclusions.items()):
        if not reason.strip():
            problems.append(f"{key}: exclusion has no reason")
        elif key not in keys:
            problems.append(f"{key}: stale exclusion, the function does not exist")
    for function in functions:
        if function.excluded is not None:
            continue
        lines = function.body_lines & executable.get(function.module, frozenset())
        covered = bool(lines & tested.get(function.module, frozenset()))
        if exclusions.get(function.key, "").strip():
            if covered:
                problems.append(f"{function.key}: stale exclusion, the function is covered")
            continue
        if not covered:
            problems.append(function.label)
    return problems


def excluded_functions(functions: Iterable[FunctionInfo]) -> list[str]:
    return [f"{f.label} ({f.excluded})" for f in functions if f.excluded is not None]
