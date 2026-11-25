"""Import scan: every third-party import is pinned in requirements.txt, and every pin is imported."""

from __future__ import annotations

import ast
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

IMPORT_TO_DISTRIBUTION: dict[str, str] = {"pytest": "pytest", "_pytest": "pytest", "hypothesis": "hypothesis", "pandas": "pandas", "pydantic": "pydantic", "pyarrow": "pyarrow"}
SCAN_ROOTS: tuple[str, ...] = ("src", "scripts", "tests")


def imported_top_level_names(roots: Sequence[Path]) -> set[str]:
    """Top-level module names of every absolute import under ``roots``."""
    names: set[str] = set()
    for root in roots:
        for path in root.rglob("*.py"):
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Import):
                    names.update(alias.name.split(".")[0] for alias in node.names)
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    names.add(node.module.split(".")[0])
    return names


def first_party_names(roots: Sequence[Path]) -> set[str]:
    """Modules and packages that live in the scanned roots (``src`` packages, scripts, ``tests``)."""
    names = {"tests"}
    for root in roots:
        names.update(p.stem for p in root.glob("*.py"))
        names.update(p.name for p in root.iterdir() if p.is_dir() and (p / "__init__.py").exists())
    return names


def third_party_distributions(names: set[str], first_party: set[str], name_map: Mapping[str, str] = IMPORT_TO_DISTRIBUTION) -> set[str]:
    """Distribution names for imports that are neither standard library nor first party.

    An unknown import keeps its own name, so it is reported as unpinned.
    """
    outside = {n for n in names if n not in sys.stdlib_module_names and n not in first_party and n != "__future__"}
    return {name_map.get(n, n) for n in outside}


def find_pin_mismatches(imported: set[str], pinned: set[str]) -> tuple[set[str], set[str]]:
    """(imported but not pinned, pinned but not imported)."""
    return imported - pinned, pinned - imported