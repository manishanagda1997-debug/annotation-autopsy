"""Checks shared by every study dataset (design C7, R6.8, R6.9, R10.1, R10.2, R10.11, R20.18, R20.20).

Each check returns ``StudyCheckResult`` objects. ``expected`` and ``observed`` hold counts and
fixed-key dicts of counts only. Row-level diagnostics (paths, worker IDs, field names) go to
``details``, which the committed Evidence_Summary never copies. No check reads a Research_Only_File:
research consistency comes from ``load_checks.json``.
"""

from __future__ import annotations

import json
from collections import Counter
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.fileio import sha256_file
from annotation_autopsy.ingest.loader import LoadError
from annotation_autopsy.ingest.study.checks.base import (
    StudyCheckResult,
    UNCHECKED_DEFINITION_REASON,
    StudyStatus,
    resolve_figures,
    status_for,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.docs import ScopeFile
from annotation_autopsy.ingest.study.field_mapping import check_columns
from annotation_autopsy.ingest.study.loader import DEFAULT_DELIMITERS, TABULAR_FORMATS
from annotation_autopsy.ingest.study.parquet import read_parquet_header, read_parquet_records
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_shared_table, read_table
from annotation_autopsy.ingest.study.tabular import read_header_line, read_headerless_records, read_json_records, read_records
from annotation_autopsy.ingest.study.timing import (
    TIMING_FIELDS,
    TIMING_MEANING_FIELD,
    TIMING_VALUE_TARGET,
    MixedTimingError,
    timing_series,
)
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id

LOAD_CHECKS_NAME = "load_checks.json"
SHARED_TABLE_NAME = "shared_table.csv"
MODEL_EVALUATION_NAME = "model_evaluation.csv"
SOURCE_ROWS_FIGURE = "source_rows"
SOURCE_ROWS_NO_FIGURE_REASON = (
    "No author-published total of all source rows is recorded in the Dataset_Record, so the observed count "
    "has no published total to compare against."
)
SUSPICIOUS_WORDS: frozenset[str] = frozenset({"na", "nan", "none", "null", "n/a"})

Row = tuple[str | None, ...]


def _result(
    name: str,
    requirements: tuple[str, ...],
    status: StudyStatus,
    expected: JsonValue,
    observed: JsonValue,
    details: JsonValue,
    sources: tuple[str, ...] = (),
    reason: str | None = None,
) -> StudyCheckResult:
    return StudyCheckResult(name, requirements, status, expected, observed, details, sources, reason)


def _pass_or_fail(problems: list[Any]) -> StudyStatus:
    return "fail" if problems else "pass"


# ------------------------------------------------------------------ inputs


def _raw_path(ctx: StudyCheckContext, canonical: str) -> Path:
    return ctx.raw_base.joinpath(*canonical.split("/"))


def _collected(ctx: StudyCheckContext) -> list[ScopeFile]:
    return [f for f in ctx.scope.files if f.role == "collect"]


def _collected_tabular(ctx: StudyCheckContext) -> list[ScopeFile]:
    return [f for f in _collected(ctx) if f.format in TABULAR_FORMATS]


def load_checks(ctx: StudyCheckContext) -> dict[str, Any]:
    """``load_checks.json`` of the loader run. Raises ``LoadError`` when it is missing or unreadable."""
    if "load_checks" not in ctx.cache:
        path = ctx.processed_dir / LOAD_CHECKS_NAME
        try:
            ctx.cache["load_checks"] = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            raise LoadError(f"{LOAD_CHECKS_NAME} is missing or unreadable: {type(exc).__name__}") from exc
    return ctx.cache["load_checks"]  # type: ignore[no-any-return]


def shared_rows(ctx: StudyCheckContext) -> list[Row]:
    """Rows of the Shared_Table, or an empty list when the dataset writes none."""
    if "shared" not in ctx.cache:
        path = ctx.processed_dir / SHARED_TABLE_NAME
        listed = SHARED_TABLE_NAME in load_checks(ctx).get("tables", [])
        if not listed and not path.is_file():
            ctx.cache["shared"] = []
        else:
            ctx.cache["shared"] = read_shared_table(path)[1]
    return ctx.cache["shared"]  # type: ignore[no-any-return]


def _column(rows: list[Row], name: str) -> list[str | None]:
    index = SHARED_COLUMNS.index(name)
    return [row[index] for row in rows]


# ------------------------------------------------------------------ files and mapping


def check_files_present(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    files = _collected(ctx)
    missing = [f.path for f in files if not _raw_path(ctx, f.path).is_file()]
    return [_result("files.present", ("10.1", "10.2"), _pass_or_fail(missing), len(files),
                    len(files) - len(missing), {"missing": missing})]


def _pin_problem(ctx: StudyCheckContext, file: ScopeFile, entries: Mapping[str, Any]) -> dict[str, str] | None:
    entry = entries.get(file.path)
    if entry is None:
        return {"path": file.path, "problem": "no Pin_File entry"}
    path = _raw_path(ctx, file.path)
    if not path.is_file():
        return {"path": file.path, "problem": "raw file is missing"}
    if path.stat().st_size != entry.size or sha256_file(path) != entry.sha256:
        return {"path": file.path, "problem": "size or SHA-256 differs from the pin"}
    return None


def check_pins_match(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    entries = {e.path: e for e in ctx.pin.entries}
    files = _collected(ctx)
    problems = [p for f in files if (p := _pin_problem(ctx, f, entries)) is not None]
    return [_result("files.pins_match", ("10.1", "10.2"), _pass_or_fail(problems), len(files),
                    len(files) - len(problems), {"problems": problems})]  # type: ignore[arg-type]


def check_mapping_complete(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems: list[str] = []
    groups = ctx.mapping.groups
    used = {f.group for f in _collected_tabular(ctx)}
    problems += [f"group {g!r} has a collected file but no mapping" for g in sorted(used - set(groups))]
    problems += [f"mapping group {g!r} has no collected tabular file" for g in sorted(set(groups) - used)]
    for group in groups.values():
        problems += [
            f"group {group.group_id!r}: column {c.source_column!r} has no missing-code source"
            for c in group.columns
            if not c.missing_code_source.strip()
        ]
    total = sum(len(g.columns) for g in groups.values())
    return [_result("mapping.complete", ("5.1", "10.11"), _pass_or_fail(problems), len(groups) + total,
                    len(groups) + total - len(problems), {"problems": problems})]


def _delimiter(file: ScopeFile) -> str:
    return file.delimiter or DEFAULT_DELIMITERS[file.format]


def _header_problem(ctx: StudyCheckContext, file: ScopeFile) -> str | None:
    group = ctx.mapping.groups.get(file.group)
    if group is None:
        return f"{file.path}: no mapping group {file.group!r}"
    header = read_header_line(_raw_path(ctx, file.path), _delimiter(file))
    problems = check_columns(header, group)
    return None if problems.ok else f"{file.path}: {problems.describe()}"


def _positions(ctx: StudyCheckContext, file: ScopeFile) -> tuple[str, ...]:
    """Declared positions of a headerless group (``### Records``); empty when the file has a header."""
    group = ctx.mapping.groups.get(file.group)
    return group.records.positions if group is not None and group.records is not None else ()


def check_headers(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    delimited = [f for f in _collected_tabular(ctx) if f.format in DEFAULT_DELIMITERS]
    files = [f for f in delimited if not _positions(ctx, f)]
    headerless = [f.path for f in delimited if _positions(ctx, f)]
    problems: list[str] = []
    for file in files:
        try:
            problem = _header_problem(ctx, file)
        except Exception as exc:  # an unreadable file is a problem of this file only
            problem = f"{file.path}: {type(exc).__name__}: {exc}"
        if problem is not None:
            problems.append(problem)
    details: dict[str, JsonValue] = {"problems": problems}  # type: ignore[dict-item]
    if headerless:  # the key exists only for a dataset with a declared headerless layout
        details["headerless_files"] = headerless  # type: ignore[assignment]
    return [_result("header.matches_mapping", ("5.3", "10.11"), _pass_or_fail(problems), len(files),
                    len(files) - len(problems), details)]


# ------------------------------------------------------------------ row counts


def _count_source_rows(ctx: StudyCheckContext, file: ScopeFile) -> int:
    path = _raw_path(ctx, file.path)
    if file.format in DEFAULT_DELIMITERS:
        delimiter = _delimiter(file)
        positions = _positions(ctx, file)
        if positions:
            return sum(1 for _ in read_headerless_records(path, len(positions), delimiter))
        header = read_header_line(path, delimiter)
        return sum(1 for _ in read_records(path, header, delimiter))
    if file.format == "parquet":  # same reader and header rule as the loader; the binary file is never decoded as text
        return sum(1 for _ in read_parquet_records(path, read_parquet_header(path)))
    kind = "json" if file.format == "json" else "jsonl"
    return sum(1 for _ in read_json_records(path, kind, None))


def _loader_source_counts(ctx: StudyCheckContext) -> Mapping[str, int] | None:
    try:
        counts = load_checks(ctx).get("counts", {})
    except LoadError:
        return None
    return {k[len("source_rows."):]: int(v) for k, v in counts.items() if k.startswith("source_rows.")}


def _figure_results(
    ctx: StudyCheckContext,
    name: str,
    requirements: tuple[str, ...],
    figure_id: str,
    observed: int,
    details: dict[str, JsonValue],
    no_figure_reason: str,
) -> list[StudyCheckResult]:
    """One result per author figure; ``not_verifiable`` with a reason when there is none (R10.4, R10.6)."""
    figures = resolve_figures(ctx.record, figure_id)
    if not figures:
        return [_result(name, requirements, "not_verifiable", None, observed, details, reason=no_figure_reason)]
    published: JsonValue = [
        {"value": f.value, "unit": f.unit, "version": f.version, "author_source": f.author_source} for f in figures
    ]
    statuses = status_for(figures, observed, ctx.record, name)
    return [
        _result(name, requirements, status, figure.value, observed, {**details, "published": published},
                (figure.author_source,), UNCHECKED_DEFINITION_REASON if status == "not_verifiable" else None)
        for figure, status in zip(figures, statuses, strict=True)
    ]


def check_source_row_count(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    requirements = ("10.1", "10.2", "10.3")
    counted: dict[str, int] = {}
    for file in _collected_tabular(ctx):
        counted[file.path] = _count_source_rows(ctx, file)
    total = sum(counted.values())
    loaded = _loader_source_counts(ctx)
    differing = [] if loaded is None else sorted(p for p in counted if loaded.get(p, 0) != counted[p])
    details: dict[str, JsonValue] = {"per_file": dict(sorted(counted.items())), "loader_differs": differing}  # type: ignore[dict-item]
    if differing:
        return [_result("rows.source_count", requirements, "fail", total, total, details)]
    return _figure_results(
        ctx, "rows.source_count", requirements, SOURCE_ROWS_FIGURE, total, details, SOURCE_ROWS_NO_FIGURE_REASON
    )


def _count_key(table_file: str) -> str | None:
    if table_file == SHARED_TABLE_NAME:
        return "shared_rows"
    if table_file == MODEL_EVALUATION_NAME:
        return "model_evaluation_rows"
    if table_file == "model_explanation.csv":
        return "model_explanation_rows"
    if table_file.startswith("linked_") and table_file.endswith(".csv"):
        return "linked_rows." + table_file[len("linked_"):-len(".csv")]
    return None


def check_table_row_counts(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    document = load_checks(ctx)
    counts = document.get("counts", {})
    expected = observed = 0
    problems: list[str] = []
    for table in document.get("tables", []):
        key = _count_key(table)
        if key is None:
            continue
        want = int(counts.get(key, 0))
        got = len(read_table(ctx.processed_dir / table)[1])
        expected, observed = expected + want, observed + got
        if want != got:
            problems.append(f"{table}: loader counted {want}, file has {got}")
    return [_result("tables.row_counts", ("10.1", "10.11"), _pass_or_fail(problems), expected, observed,
                    {"problems": problems})]


# ------------------------------------------------------------------ Missing_Values


def _missing_profile(rows: list[Row]) -> tuple[dict[str, int], list[str], list[str]]:
    """(count by partly-missing field, all-missing fields, complete fields) of the Shared_Table."""
    partial: dict[str, int] = {}
    all_missing: list[str] = []
    complete: list[str] = []
    for name in SHARED_COLUMNS:
        missing = sum(1 for v in _column(rows, name) if v is None)
        if rows and missing == len(rows):
            all_missing.append(name)
        elif missing == 0:
            complete.append(name)
        else:
            partial[name] = missing
    return partial, all_missing, complete


def check_missing_counts(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    rows = shared_rows(ctx)
    partial, all_missing, complete = _missing_profile(rows)
    details: dict[str, JsonValue] = {"row_count": len(rows), "all_missing": all_missing, "complete": complete}  # type: ignore[dict-item]
    return [_result("missing.counts_by_field", ("6.9", "10.11"), "pass", None, dict(partial), details)]  # type: ignore[arg-type]


def check_reason_recorded(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    _, all_missing, _ = _missing_profile(shared_rows(ctx))
    recorded = {m.field for m in ctx.record.missing_reasons}
    lacking = [name for name in all_missing if name not in recorded]
    return [_result("missing.reason_recorded", ("6.8", "10.11"), _pass_or_fail(lacking), len(all_missing),
                    len(all_missing) - len(lacking), {"fields_without_reason": lacking})]


def suspicious_value_counts(processed_dir: Path) -> list[dict[str, JsonValue]]:
    """Suspicious_Missing_Code_Values by table, column and exact stored value (R20.20). Changes no cell.

    A value is suspicious when, after trimming spaces and ignoring case, it is ``NA``, ``NaN``, ``None``,
    ``null`` or ``N/A``, or when it is empty or whitespace-only. Only the loader's own tables are read.
    """
    names = [SHARED_TABLE_NAME, MODEL_EVALUATION_NAME, "model_explanation.csv"]
    names += sorted(p.name for p in processed_dir.glob("linked_*.csv"))
    found: list[dict[str, JsonValue]] = []
    for name in names:
        path = processed_dir / name
        if not path.is_file():
            continue
        columns, rows = read_table(path)
        for index, column in enumerate(columns):
            counter = Counter(
                row[index] for row in rows
                if row[index] is not None and _is_suspicious(row[index])  # type: ignore[arg-type]
            )
            for value, count in sorted(counter.items(), key=lambda item: str(item[0])):
                found.append({"table": path.stem, "column": column, "value": value, "count": count,
                              "note": _suspicious_note(path.name, column, str(value))})
    return found


def _is_suspicious(value: str) -> bool:
    trimmed = value.strip()
    return trimmed == "" or trimmed.lower() in SUSPICIOUS_WORDS


def _suspicious_note(table: str, column: str, value: str) -> str:
    if table == SHARED_TABLE_NAME and column == "worker_id":
        if value.strip() == "":
            return "kept unchanged and unusable as a worker ID"
        return "not a Documented_Missing_Code; kept as a usable worker ID"
    return "kept unchanged"


# ------------------------------------------------------------------ timing, research, workers, models


def _mapping_timing_problems(ctx: StudyCheckContext) -> list[str]:
    entries = {t.field for t in ctx.record.timing}
    problems: list[str] = []
    for group in ctx.mapping.groups.values():
        for column in group.columns:
            if column.target == TIMING_VALUE_TARGET:
                if column.source_column not in entries:
                    problems.append(f"column {column.source_column!r} has no Dataset_Record timing entry")
                if column.marker:
                    problems.append(f"column {column.source_column!r} has marker {column.marker!r} but feeds a duration")
            elif column.target.startswith("shared.") and (column.marker == "content_time" or column.marker.startswith("event:")):
                problems.append(f"column {column.source_column!r} with marker {column.marker!r} feeds a shared field")
    return problems


def _timing_rows(rows: list[Row]) -> tuple[dict[str, list[dict[str, str | None]]], int]:
    """Rows with a timing cell, grouped by meaning, and the number of rows with only some of the three cells."""
    positions = {name: SHARED_COLUMNS.index(name) for name in ("dataset_id", *TIMING_FIELDS)}
    buckets: dict[str, list[dict[str, str | None]]] = {}
    partial = 0
    for row in rows:
        cells = [row[positions[n]] for n in TIMING_FIELDS]
        if all(c is None for c in cells):
            continue
        if any(c is None for c in cells):
            partial += 1
            continue
        record = {n: row[p] for n, p in positions.items()}
        buckets.setdefault(str(record[TIMING_MEANING_FIELD]), []).append(record)
    return buckets, partial


def _meaning_problem(ctx: StudyCheckContext, meaning: str, rows: list[dict[str, str | None]]) -> str | None:
    dataset_id, _, column = meaning.partition(":")
    entry = next((t for t in ctx.record.timing if t.field == column), None)
    if dataset_id != ctx.dataset_id or entry is None:
        return f"meaning {meaning!r} has no Dataset_Record timing entry for this dataset"
    try:
        series = timing_series(rows, meaning)
    except (MixedTimingError, ValueError) as exc:
        return f"meaning {meaning!r}: {exc}"
    if series.meaning.unit != entry.unit:
        return f"meaning {meaning!r}: row unit {series.meaning.unit!r} differs from the record unit {entry.unit!r}"
    return None


def check_timing_rules(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems = _mapping_timing_problems(ctx)
    buckets, partial = _timing_rows(shared_rows(ctx))
    if partial:
        problems.append(f"{partial} rows have only some of the three timing fields")
    for meaning, rows in sorted(buckets.items()):
        problem = _meaning_problem(ctx, meaning, rows)
        if problem is not None:
            problems.append(problem)
    timed = sum(len(r) for r in buckets.values())
    return [_result("timing.rules", ("7.1", "7.3", "7.4", "10.11"), _pass_or_fail(problems), 0, len(problems),
                    {"problems": problems, "rows_with_timing": timed})]


def check_research_consistent(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    document = load_checks(ctx)
    bad = document.get("attribute_inconsistencies", [])
    flagged = any(c.get("id") == "attribute_consistency" and c.get("status") == "fail" for c in document.get("checks", []))
    status: StudyStatus = "fail" if bad or flagged else "pass"
    return [_result("research.consistent_per_worker", ("5.7", "10.11"), status, 0, len(bad),
                    {"attribute_inconsistencies": bad})]


def worker_id_counts(rows: list[Row]) -> dict[str, int]:
    """Row counts of R20.18. Included rows are the rows with a usable worker ID."""
    workers = _column(rows, "worker_id")
    usable = [w for w in workers if is_usable_worker_id(w)]
    return {
        "total_rows": len(rows),
        "usable_rows": len(usable),
        "missing_rows": len(rows) - len(usable),
        "unique_usable_workers": len(set(usable)),
        "included_rows": len(usable),
        "excluded_rows": len(rows) - len(usable),
    }


def check_worker_id_counts(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    counts = worker_id_counts(shared_rows(ctx))
    group_level = not hasattr(ctx.record.worker_id_basis, "route")
    problems = ["a Group_Level_Dataset has usable worker IDs"] if group_level and counts["usable_rows"] else []
    return [_result("worker_ids.counts", ("10.11", "20.18"), _pass_or_fail(problems), None, dict(counts),  # type: ignore[arg-type]
                    {"problems": problems})]


def check_model_rows_not_workers(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    path = ctx.processed_dir / MODEL_EVALUATION_NAME
    if not path.is_file():
        return [_result("quality.model_rows_not_workers", ("8.1", "10.11"), "pass", 0, 0, {"model_table": False})]
    columns, rows = read_table(path)
    model_ids = {r[columns.index("model_id")] for r in rows} - {None}
    files = {r[columns.index("source_file")] for r in rows} - {None}
    shared = shared_rows(ctx)
    as_workers = sorted(model_ids & {w for w in _column(shared, "worker_id") if w is not None})  # type: ignore[type-var]
    in_shared = sorted({str(r).partition("#")[0] for r in _column(shared, "original_record_id")} & files)  # type: ignore[arg-type]
    problems = [*(f"model id {m!r} is a worker ID" for m in as_workers), *(f"model file {f!r} feeds the Shared_Table" for f in in_shared)]
    return [_result("quality.model_rows_not_workers", ("8.1", "10.11"), _pass_or_fail(problems), 0, len(problems),
                    {"problems": problems, "model_table": True})]


# ------------------------------------------------------------------ catalogue


def _spec(name: str, requirements: tuple[str, ...], run: Callable[[StudyCheckContext], list[StudyCheckResult]]) -> StudyCheckSpec:
    return StudyCheckSpec((name,), requirements, run)


def generic_specs() -> tuple[StudyCheckSpec, ...]:
    """The checks of every dataset, in report order."""
    return (
        _spec("files.present", ("10.1", "10.2"), check_files_present),
        _spec("files.pins_match", ("10.1", "10.2"), check_pins_match),
        _spec("mapping.complete", ("5.1", "10.11"), check_mapping_complete),
        _spec("header.matches_mapping", ("5.3", "10.11"), check_headers),
        _spec("rows.source_count", ("10.1", "10.2", "10.3"), check_source_row_count),
        _spec("tables.row_counts", ("10.1", "10.11"), check_table_row_counts),
        _spec("missing.counts_by_field", ("6.9", "10.11"), check_missing_counts),
        _spec("missing.reason_recorded", ("6.8", "10.11"), check_reason_recorded),
        _spec("timing.rules", ("7.1", "7.3", "7.4", "10.11"), check_timing_rules),
        _spec("research.consistent_per_worker", ("5.7", "10.11"), check_research_consistent),
        _spec("worker_ids.counts", ("10.11", "20.18"), check_worker_id_counts),
        _spec("quality.model_rows_not_workers", ("8.1", "10.11"), check_model_rows_not_workers),
    )
