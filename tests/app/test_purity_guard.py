"""Guard: modules that hold no UI code never import Flask, Jinja2 or Werkzeug (requirement 21.3)."""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "annotation_autopsy"
FORBIDDEN = {"flask", "jinja2", "werkzeug"}


def pure_modules(src: Path = SRC) -> list[Path]:
    """Every module of ``report/`` and ``app/`` except the web package."""
    modules = [p for p in (src / "report").rglob("*.py")]
    modules += [p for p in (src / "app").rglob("*.py") if "web" not in p.relative_to(src / "app").parts]
    return sorted(modules)


def forbidden_imports(path: Path) -> set[str]:
    """Top-level names of forbidden imports found in ``path``."""
    found: set[str] = set()
    for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
        if isinstance(node, ast.Import):
            found.update(a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            found.add(node.module.split(".")[0])
    return {n.lower() for n in found} & FORBIDDEN


def test_report_and_app_packages_import() -> None:
    import annotation_autopsy.app  # noqa: F401
    import annotation_autopsy.report  # noqa: F401


def test_pure_modules_do_not_import_flask_jinja2_or_werkzeug() -> None:
    offenders = {str(p.relative_to(SRC)): sorted(forbidden_imports(p)) for p in pure_modules()}
    assert {k: v for k, v in offenders.items() if v} == {}


def test_guard_detects_a_planted_flask_import(tmp_path: Path) -> None:
    planted = tmp_path / "planted.py"
    planted.write_text("from flask import Flask\nimport jinja2.ext\n", encoding="utf-8")
    assert forbidden_imports(planted) == {"flask", "jinja2"}

