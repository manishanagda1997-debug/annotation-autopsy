"""CrowdSpeech checks (design C7, task 12.1; R3.2, R3.3, R7.2, R8.4, R8.5, R10.1, R10.4).

Six checks, each reading only the Field_Mapping, the Dataset_Record, the Scope_Decision, ``load_checks.json``, the
Shared_Table and the reference table that the loader wrote. No check reads a Raw_File, and none opens, fetches or decodes audio.

* ``crowdspeech.transcription_links``: exactly one group maps the transcription, and it has exactly one worker ID,
  one task ID and one human response column. Every other group (the ground-truth references) maps the task ID and
  no other shared field, so a reference never gets a Worker_Key and never becomes a worker submission. Every
  Shared_Table row has a usable worker ID, a task ID and a transcription that is not a Missing_Value. An empty
  transcription text is counted, not failed.
* ``crowdspeech.row_count_equals_transcriptions``: the number of Shared_Table rows equals the number of source
  transcriptions that the loader counted, in total and for each collected file.
* ``crowdspeech.no_audio``: the Scope_Decision states the audio policy and collects no audio file, and no column is
  a Model_Input, so the audio reference stays task ID text.
* ``crowdspeech.no_annotation_time``: no column feeds a duration or an event time, no timing entry is recorded, the
  Missing_Reason_Record says "no annotation timing recorded" and no Shared_Table timing cell is filled.
* ``crowdspeech.distinct_workers``: the number of distinct usable worker IDs against the author figure
  ``crowdspeech_worker_count``. The figure's definition is not checked, so the result is ``not_verifiable``.
* ``crowdspeech.reference_links``: counts the ground-truth references that match a crowd task, match none, or repeat,
  and the crowd tasks without a reference. No join is assumed. It fails only when a reference has no task ID, the
  reference table holds a worker column, or the loader wrote no reference table.

The details of a result hold counts and original record IDs only, never a transcription, a worker ID or an audio
reference.
"""
from __future__ import annotations

from collections import Counter

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import (
    UNCHECKED_DEFINITION_REASON,
    StudyCheckResult,
    StudyStatus,
    resolve_figures,
    status_for,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.checks.generic import load_checks, shared_rows
from annotation_autopsy.ingest.study.classes import MARKER_EVENT_PREFIX, target_kind
from annotation_autopsy.ingest.study.field_mapping import MappedColumn
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_table
from annotation_autopsy.ingest.study.timing import TIMING_FIELDS, TIMING_VALUE_TARGET
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id

WORKER_TARGET = "shared.worker_id"
TASK_TARGET = "shared.task_id"
RESPONSE_TARGET = "shared.human_response"
LINK_TARGETS: tuple[str, ...] = (WORKER_TARGET, TASK_TARGET, RESPONSE_TARGET)
AUDIO_SUFFIXES: tuple[str, ...] = (".mp3", ".wav", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".webm")
AUDIO_FORMATS: frozenset[str] = frozenset({"audio", "mp3", "wav", "flac", "ogg", "opus", "m4a", "aac", "webm"})
NO_TIMING_TEXT = "no annotation timing recorded"
WORKER_FIGURE = "crowdspeech_worker_count"
MAX_LISTED = 20
NO_WORKER_FIGURE_REASON = (
    "No author-reported worker count is recorded in the Dataset_Record, so the observed count has no published "
    "figure to compare against."
)

REQUIREMENTS_LINKS: tuple[str, ...] = ("8.4", "8.5", "10.1")
REQUIREMENTS_COUNT: tuple[str, ...] = ("8.5", "9.5", "10.1")
REQUIREMENTS_AUDIO: tuple[str, ...] = ("3.2", "3.3", "10.1")
REQUIREMENTS_TIME: tuple[str, ...] = ("7.2", "10.1")
REQUIREMENTS_WORKERS: tuple[str, ...] = ("2.9", "10.1", "10.4")

NAME_LINKS = "crowdspeech.transcription_links"
NAME_COUNT = "crowdspeech.row_count_equals_transcriptions"
NAME_AUDIO = "crowdspeech.no_audio"
NAME_TIME = "crowdspeech.no_annotation_time"
NAME_WORKERS = "crowdspeech.distinct_workers"
NAME_REFS = "crowdspeech.reference_links"
REQUIREMENTS_REFS: tuple[str, ...] = ("8.4", "10.1")
REFERENCE_FILE = "linked_reference_transcription.csv"

Row = tuple[str | None, ...]


# ------------------------------------------------------------------ inputs


def _mapped(ctx: StudyCheckContext) -> list[MappedColumn]:
    return [c for group in ctx.mapping.groups.values() for c in group.columns]


def _result(name: str, requirements: tuple[str, ...], problems: list[str], counts: dict[str, JsonValue]) -> list[StudyCheckResult]:
    status: StudyStatus = "fail" if problems else "pass"
    details: dict[str, JsonValue] = {"problems": list(problems[:MAX_LISTED]), "counts": counts}
    return [StudyCheckResult(name, requirements, status, 0, len(problems), details, ())]


def _cell(row: Row, name: str) -> str | None:
    return row[SHARED_COLUMNS.index(name)]


def _record_file(record_id: str | None) -> str:
    """The Canonical_Path part of a flat-path original record ID ``<path>#<number>``."""
    return (record_id or "").rpartition("#")[0]


# ------------------------------------------------------------------ transcription links


def _crowd_group_problems(columns: tuple[MappedColumn, ...], group_id: str) -> list[str]:
    """A transcription group needs exactly one worker ID, one task ID and one transcription column."""
    problems: list[str] = []
    for target in LINK_TARGETS:
        found = [c for c in columns if c.target == target]
        if len(found) != 1:
            problems.append(f"group {group_id}: {len(found)} columns with target {target}, expected exactly 1")
        elif found[0].field_class != "shared" or found[0].derived:
            problems.append(f"group {group_id}: column {found[0].source_column!r} with target {target} must be class shared and not derived")
    return problems


def _reference_group_problems(columns: tuple[MappedColumn, ...], group_id: str) -> list[str]:
    """A group without a transcription column (the ground-truth references) maps the task ID and no other shared field."""
    shared = sorted(c.target for c in columns if target_kind(c.target) == "shared")
    if shared != [TASK_TARGET]:
        return [f"group {group_id}: a reference group must map {TASK_TARGET} and no other shared field, found {shared}"]
    return []


def _link_mapping_problems(ctx: StudyCheckContext) -> list[str]:
    crowd = [g for g in ctx.mapping.groups.values() if any(c.target == RESPONSE_TARGET for c in g.columns)]
    if len(crowd) != 1:
        return [f"the mapping has {len(crowd)} groups with target {RESPONSE_TARGET}, expected exactly 1"]
    problems = _crowd_group_problems(crowd[0].columns, crowd[0].group_id)
    for group in ctx.mapping.groups.values():
        if group is not crowd[0]:
            problems += _reference_group_problems(group.columns, group.group_id)
    return problems


def _unlinked(rows: list[Row]) -> tuple[list[str], dict[str, int]]:
    """Problems naming record IDs only, and counts of the rows that break a link."""
    problems: list[str] = []
    counts = {"rows_without_usable_worker_id": 0, "rows_without_task_id": 0, "rows_without_transcription": 0}
    for row in rows:
        record_id = _cell(row, "original_record_id")
        worker, task = _cell(row, "worker_id"), _cell(row, "task_id")
        broken: list[str] = []
        if worker is None or not is_usable_worker_id(worker):
            counts["rows_without_usable_worker_id"] += 1
            broken.append("no usable worker ID")
        if task is None or task.strip() == "":
            counts["rows_without_task_id"] += 1
            broken.append("no task ID")
        if _cell(row, "human_response") is None:
            counts["rows_without_transcription"] += 1
            broken.append("no transcription")
        if broken:
            problems.append(f"{record_id}: {', '.join(broken)}")
    return problems, counts


def _link_counts(rows: list[Row]) -> dict[str, JsonValue]:
    per_task = Counter(_cell(r, "task_id") for r in rows)
    pairs = Counter((_cell(r, "task_id"), _cell(r, "worker_id")) for r in rows)
    sizes = list(per_task.values())
    return {
        "rows": len(rows),
        "empty_transcriptions": sum(1 for r in rows if _cell(r, "human_response") == ""),
        "distinct_tasks": len(per_task),
        "transcriptions_per_task_min": min(sizes) if sizes else 0,
        "transcriptions_per_task_max": max(sizes) if sizes else 0,
        "rows_repeating_a_task_worker_pair": sum(n - 1 for n in pairs.values()),
    }


def check_transcription_links(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems = _link_mapping_problems(ctx)
    rows = shared_rows(ctx)
    if not rows:
        problems.append("the Shared_Table holds no row, so no transcription is linked")
    row_problems, broken = _unlinked(rows)
    counts: dict[str, JsonValue] = {**_link_counts(rows), **broken}
    return _result(NAME_LINKS, REQUIREMENTS_LINKS, [*problems, *row_problems], counts)


# ------------------------------------------------------------------ row count


def _transcription_files(ctx: StudyCheckContext) -> list[str]:
    groups = {g.group_id for g in ctx.mapping.groups.values() if any(c.target == RESPONSE_TARGET for c in g.columns)}
    return [f.path for f in ctx.scope.files if f.role == "collect" and f.group in groups]


def check_row_count(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    counted = {k[len("source_rows."):]: int(v) for k, v in load_checks(ctx).get("counts", {}).items()
               if k.startswith("source_rows.")}
    files = _transcription_files(ctx)
    per_file = Counter(_record_file(_cell(r, "original_record_id")) for r in shared_rows(ctx))
    problems = [f"{path}: the loader counted no source rows" for path in files if path not in counted]
    problems += [
        f"{path}: {per_file.get(path, 0)} Shared_Table rows for {counted[path]} source transcriptions"
        for path in files if path in counted and per_file.get(path, 0) != counted[path]
    ]
    problems += [f"{path}: Shared_Table rows name a file that is not collected" for path in sorted(set(per_file) - set(files))]
    expected = sum(counted.get(p, 0) for p in files)
    observed = sum(per_file.values())
    if expected != observed:
        problems.append(f"{observed} Shared_Table rows for {expected} source transcriptions")
    counts: dict[str, JsonValue] = {"files": len(files), "source_transcriptions": expected, "shared_rows": observed}
    return _result(NAME_COUNT, REQUIREMENTS_COUNT, problems, counts)


# ------------------------------------------------------------------ no audio


def _is_audio(path: str, file_format: str) -> bool:
    return path.lower().endswith(AUDIO_SUFFIXES) or file_format.lower() in AUDIO_FORMATS


def check_no_audio(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    problems: list[str] = []
    if ctx.scope.audio_policy is None:
        problems.append("the Scope_Decision does not state whether audio files are collected")
    collected = [f for f in ctx.scope.files if f.role == "collect"]
    problems += [f"{f.path}: an audio file is collected" for f in collected if _is_audio(f.path, f.format)]
    problems += [
        f"column {c.source_column!r} targets {c.target!r}; no column is a Model_Input"
        for c in _mapped(ctx) if target_kind(c.target) == "model_input"
    ]
    return _result(NAME_AUDIO, REQUIREMENTS_AUDIO, problems, {"collected_files": len(collected)})


# ------------------------------------------------------------------ no annotation time


def _time_mapping_problems(ctx: StudyCheckContext) -> list[str]:
    problems: list[str] = []
    for column in _mapped(ctx):
        field = column.target.partition(".")[2]
        if column.target == TIMING_VALUE_TARGET or (target_kind(column.target) == "shared" and field in TIMING_FIELDS):
            problems.append(f"column {column.source_column!r} targets {column.target!r}, a duration field")
        if column.marker.startswith(MARKER_EVENT_PREFIX):
            problems.append(f"column {column.source_column!r} has the event marker {column.marker!r}")
    return problems


def _time_record_problems(ctx: StudyCheckContext) -> list[str]:
    problems: list[str] = []
    if ctx.record.timing:
        problems.append("the Dataset_Record documents a timing field, but no source documents one")
    reasons = [m.reason for m in ctx.record.missing_reasons if m.field == TIMING_FIELDS[0]]
    if not any(NO_TIMING_TEXT in r for r in reasons):
        problems.append(f"the Missing_Reason_Record of {TIMING_FIELDS[0]} does not state {NO_TIMING_TEXT!r}")
    return problems


def check_no_annotation_time(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    rows = shared_rows(ctx)
    problems = [*_time_mapping_problems(ctx), *_time_record_problems(ctx)]
    filled = sum(1 for row in rows for name in TIMING_FIELDS if _cell(row, name) is not None)
    if filled:
        problems.append(f"{filled} Shared_Table timing cells are filled")
    return _result(NAME_TIME, REQUIREMENTS_TIME, problems, {"shared_rows": len(rows)})


# ------------------------------------------------------------------ distinct workers


def check_distinct_workers(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """Distinct usable worker IDs by exact text, compared with every ``crowdspeech_worker_count`` figure."""
    workers = {w for r in shared_rows(ctx) if (w := _cell(r, "worker_id")) is not None and is_usable_worker_id(w)}
    observed = len(workers)
    details: dict[str, JsonValue] = {"distinct_workers": observed}
    figures = resolve_figures(ctx.record, WORKER_FIGURE)
    if not figures:
        return [StudyCheckResult(NAME_WORKERS, REQUIREMENTS_WORKERS, "not_verifiable", None, observed, details, (),
                                 NO_WORKER_FIGURE_REASON)]
    statuses = status_for(figures, observed, ctx.record, NAME_WORKERS)
    return [
        StudyCheckResult(NAME_WORKERS, REQUIREMENTS_WORKERS, status, figure.value, observed, details,
                         (figure.author_source,), UNCHECKED_DEFINITION_REASON if status == "not_verifiable" else None)
        for figure, status in zip(figures, statuses, strict=True)
    ]


# ------------------------------------------------------------------ reference links


def _reference_rows(ctx: StudyCheckContext) -> tuple[tuple[str, ...], list[Row]] | None:
    """Columns and rows of the reference table, or None when the loader did not write it."""
    if REFERENCE_FILE not in load_checks(ctx).get("tables", []):
        return None
    columns, rows = read_table(ctx.processed_dir / REFERENCE_FILE)
    return tuple(columns), rows


def _reference_counts(task_ids: list[str | None], crowd_tasks: set[str]) -> dict[str, JsonValue]:
    present = [t for t in task_ids if t is not None and t.strip() != ""]
    repeats = Counter(present)
    distinct = set(present)
    return {
        "references": len(task_ids),
        "references_without_task_id": len(task_ids) - len(present),
        "references_matching_a_crowd_task": sum(1 for t in present if t in crowd_tasks),
        "references_matching_no_crowd_task": sum(1 for t in present if t not in crowd_tasks),
        "repeated_reference_task_ids": sum(n - 1 for n in repeats.values()),
        "crowd_tasks_without_reference": len(crowd_tasks - distinct),
    }


def check_reference_links(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """Counts how the ground-truth references relate to the crowd tasks. It fails only for a reference without a task
    ID, a reference table that holds a worker column, or a missing reference table. Matches are counted, not assumed."""
    loaded = _reference_rows(ctx)
    if loaded is None:
        return _result(NAME_REFS, REQUIREMENTS_REFS, [f"the loader wrote no {REFERENCE_FILE}"], {"references": 0})
    columns, rows = loaded
    task_index = columns.index("task_id")
    crowd_tasks = {t for r in shared_rows(ctx) if (t := _cell(r, "task_id")) is not None}
    counts = _reference_counts([row[task_index] for row in rows], crowd_tasks)
    problems: list[str] = []
    if counts["references_without_task_id"]:
        problems.append(f"{counts['references_without_task_id']} references have no task ID")
    if "worker_id" in columns:
        problems.append(f"{REFERENCE_FILE} has a worker_id column; a reference is never a worker submission")
    return _result(NAME_REFS, REQUIREMENTS_REFS, problems, counts)


# ------------------------------------------------------------------ catalogue


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """The CrowdSpeech checks, in report order."""
    return (
        StudyCheckSpec((NAME_LINKS,), REQUIREMENTS_LINKS, check_transcription_links),
        StudyCheckSpec((NAME_COUNT,), REQUIREMENTS_COUNT, check_row_count),
        StudyCheckSpec((NAME_AUDIO,), REQUIREMENTS_AUDIO, check_no_audio),
        StudyCheckSpec((NAME_TIME,), REQUIREMENTS_TIME, check_no_annotation_time),
        StudyCheckSpec((NAME_WORKERS,), REQUIREMENTS_WORKERS, check_distinct_workers),
        StudyCheckSpec((NAME_REFS,), REQUIREMENTS_REFS, check_reference_links),
    )
