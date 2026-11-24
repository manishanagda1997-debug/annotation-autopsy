"""GoEmotions checks (design C7, task 14.1, R5.1, R5.2, R7.3, R7.7, R10.1).

Five checks, each reading only the Field_Mapping, the Dataset_Record, the Scope_Decision and the tables the
loader wrote. No check reads a Raw_File, a Research_Only_File or a comment text.

* ``goemotions.author_not_loaded``: the Reddit username column is dropped in the Field_Mapping, with a reason,
  and no output table has a column of that name.
* ``goemotions.no_annotation_time``: no column feeds a duration or an event time, no timing entry is recorded,
  the Shared_Table timing cells are all missing, and the comment timestamp is kept only in the one
  ``content_time`` column of a linked table.
* ``goemotions.label_columns_separate``: the emotion columns, Neutral included, are binary and stay in their own
  table. The rater flag that an example was very unclear stays in a table of its own. Neither is merged into the
  other, and no empty emotion row is read as Neutral: the check only counts such rows.
* ``goemotions.record_ids``: every ``original_record_id`` is ``<canonical path>#<1-based data-record number>``,
  is unique, runs 1, 2, 3 and so on within its file, follows the scope order of the files, and is the same list
  in every record-grain linked table.
* ``goemotions.rater_comment_pairs_unique``: the pair of comment ID and worker ID is not assumed to identify one
  rating. The check counts the Shared_Table rows that repeat an earlier pair and fails when there are any. The
  Shared_Table rows come from the group's Key_Only_Shared_Rows opt-in, so a mapping without the opt-in, or a load
  without a Shared_Table, fails the check instead of passing it unchecked.

The details of a result hold names and counts only, never a comment, a worker ID or a timestamp value.
"""
from __future__ import annotations

import re
from collections.abc import Iterable

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, StudyStatus
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.checks.generic import load_checks, shared_rows
from annotation_autopsy.ingest.study.classes import MARKER_CONTENT_TIME, MARKER_EVENT_PREFIX, target_kind, target_table
from annotation_autopsy.ingest.study.field_mapping import MappedColumn
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_table
from annotation_autopsy.ingest.study.tabular import read_header_line
from annotation_autopsy.ingest.study.timing import TIMING_FIELDS, TIMING_VALUE_TARGET
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id

AUTHOR_COLUMN = "author"
SOURCE_TIME_COLUMN = "created_utc"
CONTENT_TIME_FIELD = "content_time"
UNCLEAR_COLUMN = "example_very_unclear"
NEUTRAL_COLUMN = "neutral"
EMOTION_TABLE = "emotion_labels"
UNCLEAR_TABLE = "unclear_flag"
RECORD_KEY = "original_record_id"
SHARED_TABLE_NAME = "shared_table.csv"
BINARY_VALUES: frozenset[str] = frozenset({"0", "1"})
MAX_UNCLEAR_VALUES = 2
_RECORD_ID = re.compile(r"^(?P<path>.+)#(?P<number>[1-9][0-9]*)$")

REQUIREMENTS_AUTHOR: tuple[str, ...] = ("5.1", "5.2", "10.1")
REQUIREMENTS_TIME: tuple[str, ...] = ("7.3", "7.7", "10.1")
REQUIREMENTS_LABELS: tuple[str, ...] = ("5.1", "10.1")
REQUIREMENTS_IDS: tuple[str, ...] = ("6.1", "10.1")
REQUIREMENTS_PAIRS: tuple[str, ...] = ("6.1", "10.1", "14.14")

NAME_AUTHOR = "goemotions.author_not_loaded"
NAME_TIME = "goemotions.no_annotation_time"
NAME_LABELS = "goemotions.label_columns_separate"
NAME_IDS = "goemotions.record_ids"
NAME_PAIRS = "goemotions.rater_comment_pairs_unique"


# ------------------------------------------------------------------ inputs


def _mapped(ctx: StudyCheckContext) -> list[MappedColumn]:
    return [c for group in ctx.mapping.groups.values() for c in group.columns]


def _table_names(ctx: StudyCheckContext) -> list[str]:
    """Table files the loader listed in ``load_checks.json``, in sorted order."""
    return sorted(str(n) for n in load_checks(ctx).get("tables", []))


def _header(ctx: StudyCheckContext, table: str) -> list[str]:
    return read_header_line(ctx.processed_dir / table)


def _linked_name(table: str) -> str:
    return f"linked_{table}.csv"


def _result(name: str, requirements: tuple[str, ...], problems: list[str], counts: dict[str, JsonValue]) -> list[StudyCheckResult]:
    status: StudyStatus = "fail" if problems else "pass"
    details: dict[str, JsonValue] = {"problems": list(problems), "counts": counts}
    return [StudyCheckResult(name, requirements, status, 0, len(problems), details, ())]


def _shared(ctx: StudyCheckContext, column: str) -> list[str | None]:
    index = SHARED_COLUMNS.index(column)
    return [row[index] for row in shared_rows(ctx)]


# ------------------------------------------------------------------ author is never loaded


def _author_mapping_problems(ctx: StudyCheckContext) -> list[str]:
    columns = _mapped(ctx)
    source = [c for c in columns if c.source_column == AUTHOR_COLUMN]
    if not source:
        return [f"the mapping has no {AUTHOR_COLUMN!r} column, so the Reddit username column is unaccounted for"]
    problems: list[str] = []
    for column in source:
        if column.field_class != "dropped" or column.target != "dropped":
            problems.append(f"column {column.source_column!r} is {column.field_class} with target {column.target!r}, not dropped")
        elif not column.note.strip():
            problems.append(f"column {column.source_column!r} is dropped without a reason")
    problems += [
        f"column {c.source_column!r} is mapped under the internal name {AUTHOR_COLUMN!r}"
        for c in columns
        if c.internal_name == AUTHOR_COLUMN and c.field_class != "dropped"
    ]
    return problems


def check_author_not_loaded(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems = _author_mapping_problems(ctx)
    tables = _table_names(ctx)
    for table in tables:
        if AUTHOR_COLUMN in _header(ctx, table):
            problems.append(f"{table} has a column named {AUTHOR_COLUMN!r}")
    return _result(NAME_AUTHOR, REQUIREMENTS_AUTHOR, problems, {"tables": len(tables)})


# ------------------------------------------------------------------ no annotation time


def _time_mapping_problems(ctx: StudyCheckContext) -> list[str]:
    problems: list[str] = []
    for column in _mapped(ctx):
        field = column.target.partition(".")[2]
        if column.target == TIMING_VALUE_TARGET or (target_kind(column.target) == "shared" and field in TIMING_FIELDS):
            problems.append(f"column {column.source_column!r} targets {column.target!r}, a duration field")
        if column.marker.startswith(MARKER_EVENT_PREFIX):
            problems.append(f"column {column.source_column!r} has the event marker {column.marker!r}")
        marked = column.marker == MARKER_CONTENT_TIME
        if marked and (column.source_column != SOURCE_TIME_COLUMN or target_kind(column.target) != "linked"):
            problems.append(f"column {column.source_column!r} has the content_time marker but is not the comment timestamp in a linked table")
        if column.source_column == SOURCE_TIME_COLUMN and not (marked and target_kind(column.target) == "linked"):
            problems.append(f"column {column.source_column!r} is not a content_time column of a linked table")
        if column.source_column == SOURCE_TIME_COLUMN and column.internal_name != CONTENT_TIME_FIELD:
            problems.append(f"column {column.source_column!r} is not named {CONTENT_TIME_FIELD!r} in its table")
    if not any(c.source_column == SOURCE_TIME_COLUMN for c in _mapped(ctx)):
        problems.append(f"the mapping has no {SOURCE_TIME_COLUMN!r} column")
    if ctx.record.timing:
        problems.append("the Dataset_Record documents a timing field, but no source documents an annotation-time field")
    return problems


def _time_table_problems(ctx: StudyCheckContext) -> tuple[list[str], int]:
    holder_tables = {
        _linked_name(table)
        for c in _mapped(ctx)
        if c.marker == MARKER_CONTENT_TIME and (table := target_table(c.target)) is not None
    }
    problems: list[str] = []
    for table in _table_names(ctx):
        header = _header(ctx, table)
        if SOURCE_TIME_COLUMN in header:
            problems.append(f"{table} has a column named {SOURCE_TIME_COLUMN!r}")
        if CONTENT_TIME_FIELD in header and table not in holder_tables:
            problems.append(f"{table} has a {CONTENT_TIME_FIELD!r} column but is not a content-time table")
    rows = shared_rows(ctx)
    filled = 0
    for column in TIMING_FIELDS:
        filled += sum(1 for v in _shared(ctx, column) if v is not None)
    if filled:
        problems.append(f"{filled} Shared_Table timing cells are filled")
    return problems, len(rows)


def check_no_annotation_time(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems = _time_mapping_problems(ctx)
    table_problems, rows = _time_table_problems(ctx)
    return _result(NAME_TIME, REQUIREMENTS_TIME, [*problems, *table_problems], {"shared_rows": rows})


# ------------------------------------------------------------------ labels stay separate


def _label_mapping_problems(ctx: StudyCheckContext) -> tuple[list[str], list[str]]:
    emotion = [c for c in _mapped(ctx) if target_table(c.target) == EMOTION_TABLE]
    flag = [c for c in _mapped(ctx) if target_table(c.target) == UNCLEAR_TABLE]
    problems: list[str] = []
    names = [c.source_column for c in emotion]
    if NEUTRAL_COLUMN not in names:
        problems.append(f"the emotion table has no {NEUTRAL_COLUMN!r} column")
    if UNCLEAR_COLUMN in names:
        problems.append(f"{UNCLEAR_COLUMN!r} is mapped into the emotion table")
    if NEUTRAL_COLUMN in [c.source_column for c in flag]:
        problems.append(f"{NEUTRAL_COLUMN!r} is mapped into the unclear table")
    if [c.source_column for c in flag] != [UNCLEAR_COLUMN]:
        problems.append(f"the {UNCLEAR_TABLE} table holds {[c.source_column for c in flag]!r}, expected only {UNCLEAR_COLUMN!r}")
    for column in (*emotion, *flag):
        if column.field_class != "linked" or column.derived:
            problems.append(f"column {column.source_column!r} is {column.field_class}{' and derived' if column.derived else ''}")
    problems += [
        f"column {c.source_column!r} targets {c.target!r}"
        for c in _mapped(ctx)
        if c.source_column in (*names, UNCLEAR_COLUMN) and target_kind(c.target) != "linked"
    ]
    return problems, names


def _label_table_problems(ctx: StudyCheckContext, emotion_names: list[str]) -> tuple[list[str], dict[str, JsonValue]]:
    problems: list[str] = []
    counts: dict[str, JsonValue] = {}
    columns, rows = read_table(ctx.processed_dir / _linked_name(EMOTION_TABLE))
    if UNCLEAR_COLUMN in columns:
        problems.append(f"{_linked_name(EMOTION_TABLE)} has a {UNCLEAR_COLUMN!r} column")
    positions = [columns.index(n) for n in emotion_names if n in columns]
    outside = sum(1 for row in rows for i in positions if row[i] not in BINARY_VALUES)
    all_zero = sum(1 for row in rows if all(row[i] == "0" for i in positions))
    if outside:
        problems.append(f"{outside} emotion cells are not 0 or 1")
    counts.update({"rows": len(rows), "emotion_cells_outside_0_1": outside, "rows_with_all_emotion_cells_zero": all_zero})
    flag_columns, flag_rows = read_table(ctx.processed_dir / _linked_name(UNCLEAR_TABLE))
    if tuple(flag_columns[2:]) != (UNCLEAR_COLUMN,):
        problems.append(f"{_linked_name(UNCLEAR_TABLE)} has the columns {list(flag_columns[2:])!r}")
    distinct = {row[flag_columns.index(UNCLEAR_COLUMN)] for row in flag_rows} if UNCLEAR_COLUMN in flag_columns else set()
    if len(distinct) > MAX_UNCLEAR_VALUES or None in distinct:
        problems.append(f"{UNCLEAR_COLUMN} has {len(distinct)} distinct values, or a missing one; at most {MAX_UNCLEAR_VALUES} are allowed")
    counts["unclear_distinct_values"] = len(distinct)
    filled = sum(1 for v in _shared(ctx, "label_value") if v is not None)
    if filled:
        problems.append(f"{filled} Shared_Table label values are filled, which would collapse the emotion columns")
    return problems, counts


def check_label_columns_separate(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems, names = _label_mapping_problems(ctx)
    counts: dict[str, JsonValue] = {"emotion_columns": len(names)}
    if not problems:
        table_problems, table_counts = _label_table_problems(ctx, names)
        problems += table_problems
        counts.update(table_counts)
    return _result(NAME_LABELS, REQUIREMENTS_LABELS, problems, counts)


# ------------------------------------------------------------------ record IDs and lineage


def _split_id(value: str | None) -> tuple[str, int] | None:
    match = _RECORD_ID.match(value or "")
    return (match["path"], int(match["number"])) if match else None


def _id_sequence_problems(ctx: StudyCheckContext, ids: list[str | None]) -> list[str]:
    order = [f.path for f in ctx.scope.files if f.role == "collect"]
    problems: list[str] = []
    expected_next: dict[str, int] = {}
    seen_files: list[str] = []
    for value in ids:
        parts = _split_id(value)
        if parts is None:
            problems.append("a record ID is not '<canonical path>#<number>' with a number from 1")
            continue
        path, number = parts
        if path not in order:
            problems.append(f"a record ID names a file {path!r} that the Scope_Decision does not collect")
            continue
        if not seen_files or seen_files[-1] != path:
            if path in seen_files:
                problems.append(f"the rows of {path!r} are not in one block")
            seen_files.append(path)
        if number != expected_next.get(path, 1):
            problems.append(f"{path!r} record number {number} does not follow {expected_next.get(path, 1) - 1}")
        expected_next[path] = number + 1
    if [p for p in order if p in seen_files] != seen_files:
        problems.append("the files appear in a different order than in the Scope_Decision")
    if len(set(ids)) != len(ids):
        problems.append("a record ID occurs more than once")
    return problems[:20]


def _record_id_lists(ctx: StudyCheckContext) -> dict[str, list[str | None]]:
    """The ``original_record_id`` column of every loader table that has one, by table file name."""
    found: dict[str, list[str | None]] = {}
    for table in _table_names(ctx):
        if RECORD_KEY not in _header(ctx, table):
            continue
        columns, rows = read_table(ctx.processed_dir / table)
        index = columns.index(RECORD_KEY)
        found[table] = [row[index] for row in rows]
    return found


def check_record_ids(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """The IDs are read from the Shared_Table when it exists and otherwise from the first record-grain table.

    Every other record-grain table must hold the same list in the same order, so each row keeps its source file and
    record number through every table.
    """
    lists = _record_id_lists(ctx)
    if not lists:
        return _result(NAME_IDS, REQUIREMENTS_IDS, ["no output table holds an original_record_id column"], {"tables": 0})
    reference_name = "shared_table.csv" if "shared_table.csv" in lists else sorted(lists)[0]
    ids = lists[reference_name]
    problems = _id_sequence_problems(ctx, ids)
    problems += [f"{name} does not hold the record IDs of {reference_name} in the same order" for name, got in lists.items() if got != ids]
    files = {parts[0] for value in ids if (parts := _split_id(value)) is not None}
    return _result(NAME_IDS, REQUIREMENTS_IDS, problems, {"records": len(ids), "files": len(files), "tables": len(lists)})


# ------------------------------------------------------------------ comment and rater pairs


def _pairs(tasks: Iterable[str | None], workers: Iterable[str | None]) -> tuple[int, int, set[str], set[str]]:
    """Rows with a usable pair, rows repeating an earlier pair, and the distinct comments and workers."""
    seen: set[tuple[str, str]] = set()
    comments: set[str] = set()
    raters: set[str] = set()
    usable = repeated = 0
    for task, worker in zip(tasks, workers, strict=True):
        if task is None or not is_usable_worker_id(worker) or worker is None:
            continue
        usable += 1
        comments.add(task)
        raters.add(worker)
        if (task, worker) in seen:
            repeated += 1
        seen.add((task, worker))
    return usable, repeated, comments, raters


def check_rater_comment_pairs_unique(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    setup: list[str] = []
    if not any(group.shared_rows is not None for group in ctx.mapping.groups.values()):
        setup.append("no mapping group declares the Shared rows opt-in, so the ratings give no Shared_Table rows")
    if SHARED_TABLE_NAME not in _table_names(ctx):
        setup.append("the loader wrote no Shared_Table, so the pairs of comment ID and worker ID cannot be counted")
        return _result(NAME_PAIRS, REQUIREMENTS_PAIRS, setup, {"rows": 0})
    rows = shared_rows(ctx)
    usable, repeated, comments, raters = _pairs(_shared(ctx, "task_id"), _shared(ctx, "worker_id"))
    problems = list(setup)
    if repeated:
        problems.append(f"{repeated} rows repeat an earlier pair of comment ID and worker ID, so the pair does not identify one rating")
    counts: dict[str, JsonValue] = {
        "rows": len(rows), "rows_with_usable_pair": usable, "rows_repeating_a_pair": repeated,
        "distinct_comments": len(comments), "distinct_workers": len(raters),
    }
    return _result(NAME_PAIRS, REQUIREMENTS_PAIRS, problems, counts)


# ------------------------------------------------------------------ catalogue


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """The GoEmotions checks, in report order."""
    return (
        StudyCheckSpec((NAME_AUTHOR,), REQUIREMENTS_AUTHOR, check_author_not_loaded),
        StudyCheckSpec((NAME_TIME,), REQUIREMENTS_TIME, check_no_annotation_time),
        StudyCheckSpec((NAME_LABELS,), REQUIREMENTS_LABELS, check_label_columns_separate),
        StudyCheckSpec((NAME_IDS,), REQUIREMENTS_IDS, check_record_ids),
        StudyCheckSpec((NAME_PAIRS,), REQUIREMENTS_PAIRS, check_rater_comment_pairs_unique),
    )
