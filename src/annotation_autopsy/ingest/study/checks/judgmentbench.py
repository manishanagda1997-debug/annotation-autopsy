"""JudgmentBench checks (design C7, R8.1 to R8.3).

One check, reading only the documents and the tables the loader wrote:

* ``judgmentbench.autograder_not_workers``: model identifiers and the annotator references of the
  autograder files are never worker identities. The model groups are the groups of the collected files
  that declare a model identifier in the Scope_Decision. In the Field_Mapping, every column of a model
  group targets ``model_eval.*`` or ``model_expl.*``, and no source column of a model group feeds
  ``shared.worker_id`` or a research-only column in any group. In the tables, no model identifier is a
  Shared_Table worker ID, no Shared_Table row comes from a model file, the model tables have no
  ``worker_id`` column, no output table keeps the source name of a renamed model column, and every model
  evaluation row comes from a model file.

The check names no source column: it reads the rules from the Field_Mapping and the Scope_Decision. It
never compares an annotator reference with a worker ID by value, because the README describes the
reference as the ID of the human annotator whose assignment the row mirrors. It reads no
Research_Only_File: the tables it reads are the ones listed in ``load_checks.json``.
"""

from __future__ import annotations

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, StudyStatus
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.checks.generic import load_checks, shared_rows
from annotation_autopsy.ingest.study.classes import target_kind
from annotation_autopsy.ingest.study.field_mapping import MappedColumn
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_table

CHECK_NAME = "judgmentbench.autograder_not_workers"
REQUIREMENTS: tuple[str, ...] = ("8.1", "8.2", "8.3")
WORKER_COLUMN = "worker_id"
EVALUATION_TABLE = "model_evaluation.csv"
EXPLANATION_TABLE = "model_explanation.csv"
MODEL_TARGET_KINDS: tuple[str, ...] = ("model_eval", "model_expl")
WORKER_TARGET = "shared.worker_id"


def _model_files(ctx: StudyCheckContext) -> dict[str, str]:
    """Collected files that declare a model identifier, with that identifier."""
    return {f.path: f.model_id for f in ctx.scope.files if f.role == "collect" and f.model_id is not None}


def _model_columns(ctx: StudyCheckContext) -> list[tuple[str, MappedColumn]]:
    groups = {f.group for f in ctx.scope.files if f.role == "collect" and f.model_id is not None}
    return [(g.group_id, c) for g in ctx.mapping.groups.values() if g.group_id in groups for c in g.columns]


def _mapping_problems(ctx: StudyCheckContext) -> list[str]:
    model_columns = _model_columns(ctx)
    problems = [
        f"model group {group}: column {c.source_column!r} targets {c.target!r}"
        for group, c in model_columns
        if target_kind(c.target) not in MODEL_TARGET_KINDS
    ]
    sources = {c.source_column for _, c in model_columns}
    problems += [
        f"group {g.group_id}: model column {c.source_column!r} targets {c.target!r}"
        for g in ctx.mapping.groups.values()
        for c in g.columns
        if c.source_column in sources and (c.target == WORKER_TARGET or target_kind(c.target) == "research")
    ]
    return problems


def _renamed_sources(ctx: StudyCheckContext) -> set[str]:
    """Source names of ``model_eval.*`` columns that the mapping writes under another name.

    Explanation columns are left out: their text goes to ``explanation_text``, and a human Linked_Table may
    rightly hold a column with the same source name.
    """
    return {
        c.source_column
        for _, c in _model_columns(ctx)
        if target_kind(c.target) == "model_eval" and c.target.partition(".")[2] != c.source_column
    }


def _column_name_problems(ctx: StudyCheckContext) -> list[str]:
    renamed = _renamed_sources(ctx)
    problems: list[str] = []
    for name in sorted(str(n) for n in load_checks(ctx).get("tables", [])):
        columns, _ = read_table(ctx.processed_dir / name)
        problems += [f"{name} keeps the source column name {c!r}" for c in columns if c in renamed]
        if name in (EVALUATION_TABLE, EXPLANATION_TABLE) and WORKER_COLUMN in columns:
            problems.append(f"{name} has a {WORKER_COLUMN} column")
    return problems


def _evaluation_problems(ctx: StudyCheckContext, model_files: dict[str, str], workers: set[str]) -> list[str]:
    path = ctx.processed_dir / EVALUATION_TABLE
    if not path.is_file():
        return [f"{EVALUATION_TABLE} is missing although model files are collected"] if model_files else []
    columns, rows = read_table(path)
    model_ids = {r[columns.index("model_id")] for r in rows} - {None}
    sources = {r[columns.index("source_file")] for r in rows} - {None}
    problems = [f"model id {m!r} is a Shared_Table worker ID" for m in sorted(model_ids & workers)]  # type: ignore[type-var]
    problems += [f"model evaluation row from {s!r}, which declares no model_id" for s in sorted(sources - set(model_files))]  # type: ignore[type-var]
    return problems


def check_autograder_not_workers(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    model_files = _model_files(ctx)
    rows = shared_rows(ctx)
    workers = {r[SHARED_COLUMNS.index("worker_id")] for r in rows} - {None}
    record_files = {str(r[SHARED_COLUMNS.index("original_record_id")]).rpartition("#")[0] for r in rows}
    problems = _mapping_problems(ctx)
    problems += [f"declared model id {m!r} is a Shared_Table worker ID" for m in sorted(set(model_files.values()) & workers)]  # type: ignore[type-var]
    problems += [f"model file {p!r} feeds the Shared_Table" for p in sorted(record_files & set(model_files))]
    problems += _column_name_problems(ctx)
    problems += _evaluation_problems(ctx, model_files, workers)  # type: ignore[arg-type]
    status: StudyStatus = "fail" if problems else "pass"
    details: dict[str, JsonValue] = {"problems": list(problems), "model_files": len(model_files)}
    return [StudyCheckResult(CHECK_NAME, REQUIREMENTS, status, 0, len(problems), details, ())]


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """The JudgmentBench checks, in report order."""
    return (StudyCheckSpec((CHECK_NAME,), REQUIREMENTS, check_autograder_not_workers),)
