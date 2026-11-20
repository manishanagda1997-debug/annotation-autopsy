"""Study separation scan over operational source (design D8 and C14).

THIS IS A CODE-REFERENCE SCAN, NOT RUNTIME ACCESS CONTROL.

It finds names and imports written in source. It cannot stop a person or a
script from opening the research-only file, and it cannot see a path built at
run time. The runtime protection is the tests of R5.12: pipeline output is
identical with the attribute file present or absent, and the loader never
reads it.

Operational source is every module under the ``annotation_autopsy`` package
root except the ``research`` package (the same definition as
``tests.support.separation.operational_modules``). The scan flags:

* any import of ``annotation_autopsy.research``, in every form;
* an import whose last component is ``study_attributes``;
* the texts ``read_study_attributes`` and ``read_demographics``;
* the DICES stem ``dices350_demographics_research_only``;
* the file-name pattern ``_attributes_research_only.csv`` and any text
  matching ``research_only.csv``.

The bare word ``research_only`` (the Field_Class value) is not flagged.
"""

from __future__ import annotations

from pathlib import Path

from tests.support.separation import (
    RESEARCH_PACKAGE,
    Violation,
    imported_names,
    module_name,
    operational_modules,
)

STUDY_MODULE = "study_attributes"
STUDY_FORBIDDEN_TEXT: tuple[str, ...] = (
    "read_study_attributes",
    "read_demographics",
    "dices350_demographics_research_only",
    "_attributes_research_only.csv",
    "research_only.csv",
)


def _is_research_import(name: str) -> bool:
    return name == RESEARCH_PACKAGE or name.startswith(RESEARCH_PACKAGE + ".")


def _import_reason(name: str) -> str | None:
    if _is_research_import(name):
        return f"imports {name}"
    if name.rsplit(".", 1)[-1] == STUDY_MODULE:
        return f"imports {STUDY_MODULE} ({name})"
    return None


def scan_study_module(package_root: Path, path: Path) -> list[Violation]:
    module = module_name(package_root, path)
    source = path.read_text(encoding="utf-8")
    names = dict.fromkeys(imported_names(source, module, path.name == "__init__.py"))
    violations = [Violation(module, reason) for name in names if (reason := _import_reason(name))]
    violations += [Violation(module, f"mentions {text!r}") for text in STUDY_FORBIDDEN_TEXT if text in source]
    return violations


def scan_study_separation(package_root: Path) -> list[Violation]:
    """All study-separation violations in operational source under ``package_root``."""
    return [v for path in operational_modules(package_root) for v in scan_study_module(package_root, path)]
