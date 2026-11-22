"""Import boundaries of the two study scripts and their shared module ``script_steps``."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = REPO_ROOT / "scripts"
STEPS = REPO_ROOT / "src" / "annotation_autopsy" / "ingest" / "study" / "script_steps.py"
SCRIPT_NAMES = sorted(p.stem for p in SCRIPTS.glob("*.py"))


def imported_modules(path: Path) -> set[str]:
    """Top-level and dotted module names imported anywhere in a file."""
    names: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            names.add(node.module)
    return names


@pytest.mark.parametrize(
    ("script", "other"), [("load_study", "validate_study"), ("validate_study", "load_study")]
)
def test_neither_script_imports_the_other(script: str, other: str) -> None:
    modules = imported_modules(SCRIPTS / f"{script}.py")
    assert not {m for m in modules if m == other or m.startswith(other + ".")}


@pytest.mark.parametrize("script", ["load_study", "validate_study"])
def test_both_scripts_import_the_shared_module(script: str) -> None:
    assert "annotation_autopsy.ingest.study.script_steps" in imported_modules(SCRIPTS / f"{script}.py")


def test_script_steps_imports_nothing_from_scripts() -> None:
    modules = imported_modules(STEPS)
    top = {m.split(".")[0] for m in modules}
    assert not top & set(SCRIPT_NAMES)
    assert not any(m == "scripts" or m.startswith("scripts.") for m in modules)
