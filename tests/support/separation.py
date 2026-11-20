"""Static scan: operational code must not reach the research-only demographics file.

Operational code is every module under ``src/annotation_autopsy`` except the
``research`` package. The scan has two parts:

* a syntax-tree scan of imports, including relative imports, that fails on any
  import resolving to ``annotation_autopsy.research``;
* a text scan for the file name, its stem and the research module's names.

A path built dynamically at run time cannot be found this way. The runtime
tests in ``tests/test_demographics_separation.py`` cover that gap.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path

RESEARCH_PACKAGE = "annotation_autopsy.research"
FORBIDDEN_TEXT: tuple[str, ...] = (
    "dices350_demographics_research_only",
    "research_only.csv",
    "annotation_autopsy.research",
    "read_demographics",
)


@dataclass(frozen=True)
class Violation:
    module: str
    reason: str


def module_name(package_root: Path, path: Path) -> str:
    """Dotted module name of ``path``, where ``package_root`` is the ``annotation_autopsy`` folder."""
    parts = list(path.relative_to(package_root.parent).with_suffix("").parts)
    if parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


def _is_research(name: str) -> bool:
    return name == RESEARCH_PACKAGE or name.startswith(RESEARCH_PACKAGE + ".")


def _resolve_from(node: ast.ImportFrom, module: str, is_package: bool) -> str:
    if node.level == 0:
        return node.module or ""
    base = module.split(".") if is_package else module.split(".")[:-1]
    if node.level > 1:
        base = base[: len(base) - (node.level - 1)]
    return ".".join(base + ([node.module] if node.module else []))


def imported_names(source: str, module: str, is_package: bool) -> list[str]:
    """Every absolute module name an import statement in ``source`` refers to."""
    found: list[str] = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            target = _resolve_from(node, module, is_package)
            found.append(target)
            found.extend(f"{target}.{alias.name}" for alias in node.names)
    return found


def operational_modules(package_root: Path) -> list[Path]:
    research = package_root / "research"
    return sorted(p for p in package_root.rglob("*.py") if research not in p.parents)


def scan_module(package_root: Path, path: Path) -> list[Violation]:
    module = module_name(package_root, path)
    source = path.read_text(encoding="utf-8")
    violations = [
        Violation(module, f"imports {name}")
        for name in dict.fromkeys(imported_names(source, module, path.name == "__init__.py"))
        if _is_research(name)
    ]
    violations += [Violation(module, f"mentions {text!r}") for text in FORBIDDEN_TEXT if text in source]
    return violations


def scan_operational_code(package_root: Path) -> list[Violation]:
    return [v for path in operational_modules(package_root) for v in scan_module(package_root, path)]