"""Catalogue runner and the gitignored working report of the study-dataset checks (design C7).

``run_catalogue`` runs every check; a check that raises becomes ``fail`` and the run continues.
The working report (JSON and Markdown) is written to ``data/processed/<dataset_id>/``, holds every
check with its row-level details and no timestamps, and is written even when a check fails. It is a
different artefact from the committed Evidence_Summary: ``evidence.py`` and ``publish.py`` never
import this module or read this report.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import pkgutil
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.fileio import write_bytes_atomic
from annotation_autopsy.ingest.study.checks import generic
from annotation_autopsy.ingest.study.checks.base import STUDY_STATUSES, StudyCheckResult
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.paths import StudyPaths, check_dataset_id

RESERVED_MODULES: frozenset[str] = frozenset({"base", "catalogue", "context", "generic"})
CATALOGUES: dict[str, Callable[[], Sequence[StudyCheckSpec]]] = {}
"""Explicit dataset catalogues. An entry wins over the dataset module found by file name."""
REPORT_JSON = "validation_report.json"
REPORT_MD = "validation_report.md"
EVIDENCE_FOLDER = "study_datasets_validation"
MARKDOWN_LIMIT = 50
WARNING_KEY = "suspicious_missing_code_values"


# ------------------------------------------------------------------ catalogue


def catalogue_names(specs: Sequence[StudyCheckSpec]) -> list[str]:
    return [name for spec in specs for name in spec.names]


def duplicate_names(specs: Sequence[StudyCheckSpec]) -> list[str]:
    """Check names that occur more than once, sorted (R17.2)."""
    counts = Counter(catalogue_names(specs))
    return sorted(name for name, n in counts.items() if n > 1)


def dataset_module_name(dataset_id: str) -> str | None:
    """Module that holds the checks of one dataset: ``checks/<dataset_id with '-' as '_'>.py``."""
    name = check_dataset_id(dataset_id).replace("-", "_")
    if not name.isidentifier() or name in RESERVED_MODULES:
        return None
    return f"{__package__}.{name}"


def dataset_module_names() -> list[str]:
    """File names (without suffix) of every dataset module in the checks package."""
    package = importlib.import_module(__package__ or "")
    return sorted(m.name for m in pkgutil.iter_modules(package.__path__) if m.name not in RESERVED_MODULES)


def dataset_specs(dataset_id: str) -> tuple[StudyCheckSpec, ...]:
    """The dataset's own checks; empty when it has no module and no registered catalogue."""
    if dataset_id in CATALOGUES:
        return tuple(CATALOGUES[dataset_id]())
    module_name = dataset_module_name(dataset_id)
    if module_name is None or importlib.util.find_spec(module_name) is None:
        return ()
    return tuple(importlib.import_module(module_name).build_catalogue())


def build_full_catalogue(dataset_id: str) -> tuple[StudyCheckSpec, ...]:
    """Generic checks, then the dataset's checks. Raises ``ValueError`` naming a duplicated check name."""
    specs = (*generic.generic_specs(), *dataset_specs(dataset_id))
    repeated = duplicate_names(specs)
    if repeated:
        raise ValueError("duplicate check names: " + ", ".join(repeated))
    return specs


def run_catalogue(specs: Sequence[StudyCheckSpec], ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """Run every check in order. A check that raises becomes ``fail`` and the run continues (R10.5, R10.9)."""
    results: list[StudyCheckResult] = []
    for spec in specs:
        try:
            produced = spec.run(ctx)
        except Exception as exc:  # a check must never stop the run
            detail: JsonValue = {"error": f"{type(exc).__name__}: {exc}"}
            produced = [StudyCheckResult(n, spec.requirements, "fail", None, None, detail, ()) for n in spec.names]
        results.extend(produced)
    return results


# ------------------------------------------------------------------ working report


def working_report_paths(paths: StudyPaths, dataset_id: str) -> tuple[Path, Path]:
    """JSON and Markdown working report paths in ``data/processed/<dataset_id>/`` (gitignored)."""
    folder = paths.data / "processed" / check_dataset_id(dataset_id)
    return folder / REPORT_JSON, folder / REPORT_MD


def summary_counts(results: Sequence[StudyCheckResult]) -> dict[str, int]:
    counts = Counter(r.status for r in results)
    return {"total": len(results), **{status: counts.get(status, 0) for status in STUDY_STATUSES}}


def build_working_report(
    results: Sequence[StudyCheckResult], warnings: Sequence[Mapping[str, JsonValue]] = ()
) -> dict[str, JsonValue]:
    """No timestamps: reruns on the same input give identical bytes."""
    return {
        "schema_version": 1,
        "summary": dict(summary_counts(results)),  # type: ignore[dict-item]
        "checks": [r.to_json() for r in results],
        "warnings": {WARNING_KEY: [dict(w) for w in warnings]},
    }


def _cell(value: JsonValue) -> str:
    return json.dumps(value, ensure_ascii=False).replace("|", "\\|").replace("\n", " ")


def _detail_lines(result: StudyCheckResult) -> list[str]:
    details = result.details if isinstance(result.details, dict) else {}
    if not details and result.reason is None:
        return []
    lines = [f"### {result.name} ({result.status})", ""]
    if result.reason is not None:
        lines.append(f"- reason: {_cell(result.reason)}")
    for key, value in details.items():
        if isinstance(value, list):
            note = f" (first {MARKDOWN_LIMIT} shown)" if len(value) > MARKDOWN_LIMIT else ""
            lines.append(f"- {key}: {len(value)} entries{note}")
            lines += [f"  - {_cell(item)}" for item in value[:MARKDOWN_LIMIT]]
        else:
            lines.append(f"- {key}: {_cell(value)}")
    return [*lines, ""]


def _warning_lines(warnings: Sequence[Mapping[str, JsonValue]]) -> list[str]:
    if not warnings:
        return ["None.", ""]
    lines = ["| Table | Column | Stored value | Count | Note |", "|---|---|---|---|---|"]
    lines += [
        f"| {w['table']} | {w['column']} | {_cell(w['value'])} | {w['count']} | {w['note']} |"
        for w in warnings[:MARKDOWN_LIMIT]
    ]
    if len(warnings) > MARKDOWN_LIMIT:
        lines.append(f"First {MARKDOWN_LIMIT} of {len(warnings)} entries shown; the JSON report has all.")
    return [*lines, ""]


def render_working_markdown(
    results: Sequence[StudyCheckResult], warnings: Sequence[Mapping[str, JsonValue]] = ()
) -> str:
    s = summary_counts(results)
    lines = [
        "# Study dataset working validation report",
        "",
        f"{s['total']} checks: {s['pass']} pass, {s['fail']} fail, {s['not_verifiable']} not verifiable, "
        f"{s['reported_difference']} reported difference.",
        "",
        "| Check | Requirements | Status | Expected | Observed | Author sources |",
        "|---|---|---|---|---|---|",
    ]
    lines += [
        f"| {r.name} | {', '.join(r.requirements)} | {r.status} | {_cell(r.expected)} | {_cell(r.observed)} "
        f"| {_cell(list(r.author_sources))} |"
        for r in results
    ]
    lines += ["", "## Details of checks that did not pass", ""]
    others = [r for r in results if r.status != "pass"]
    if not others:
        lines += ["None.", ""]
    for r in others:
        lines += _detail_lines(r)
    lines += ["## Warnings", "", "Suspicious_Missing_Code_Values by column and stored value. No value was changed.", ""]
    lines += _warning_lines(warnings)
    return "\n".join(lines).rstrip("\n") + "\n"


def _check_target(path: Path) -> None:
    if EVIDENCE_FOLDER in path.parts:
        raise ValueError(f"the working report is never written to {EVIDENCE_FOLDER}: {path}")


def write_working_report(
    results: Sequence[StudyCheckResult],
    json_path: Path,
    md_path: Path,
    warnings: Sequence[Mapping[str, JsonValue]] = (),
) -> None:
    """Write the complete report whatever the statuses are (R10.9). Refuses the committed evidence folder."""
    _check_target(json_path)
    _check_target(md_path)
    json_path.parent.mkdir(parents=True, exist_ok=True)
    md_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(build_working_report(results, warnings), indent=2, ensure_ascii=False) + "\n"
    write_bytes_atomic(json_path, text.encode("utf-8"))
    write_bytes_atomic(md_path, render_working_markdown(results, warnings).encode("utf-8"))


def working_exit_code(results: Sequence[StudyCheckResult], refusal_reasons: Sequence[str]) -> int:
    """1 if any check failed (R10.10); else 3 if the publish gate refused; else 0."""
    if any(r.status == "fail" for r in results):
        return 1
    return 3 if refusal_reasons else 0
