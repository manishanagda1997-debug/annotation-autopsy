"""Measuring Hate Speech checks (design C7, task 19.1; R2.14, R10.1, R10.7, R10.19).

One check, ``mhs.count_gap``. It reads only the Dataset_Record, ``load_checks.json`` and the Shared_Table that the
loader wrote. No check reads a Raw_File, a Research_Only_File or a comment text.

The published counts of this dataset disagree (the Hugging Face card, the project site and the two papers give
different numbers for different units and dataset versions). The check reports the gap as one result:

* ``expected`` holds every published value of the Dataset_Record ``counts`` section, keyed by its figure ID.
* ``author_sources`` holds, for every published value, its figure ID, its unit, its version and its Author_Source.
* ``observed`` holds the Shared_Table row count and the distinct comment and annotator counts.
* While any published count is marked ``definition_unchecked``, the status is ``not_verifiable`` and nothing is
  compared (R10.19). Once every count is marked ``checked``, the observed row count is compared with the table row
  counts of the card, and an acknowledged uncertainty with the item ``mhs.count_gap`` gives ``reported_difference``
  (R10.8). The project-site annotation count and the paper counts are listed and never compared.

The check never calls the gap an error and never resolves it by choosing one published value (R10.7).
"""
from __future__ import annotations

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import StudyCheckResult, StudyStatus, status_for
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.checks.generic import load_checks, shared_rows
from annotation_autopsy.ingest.study.docs import AuthorFigure, PublishedCount
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS
from annotation_autopsy.ingest.study.worker_ids import is_usable_worker_id

NAME_GAP = "mhs.count_gap"
REQUIREMENTS_GAP: tuple[str, ...] = ("2.14", "10.1", "10.7", "10.19")
SHARED_TABLE_NAME = "shared_table.csv"
ROW_FIGURES: tuple[str, ...] = ("mhs_card_rows", "mhs_card_dataset_info_rows")
SITE_FIGURE = "mhs_site_annotations"
REQUIRED_FIGURES: tuple[str, ...] = (ROW_FIGURES[0], SITE_FIGURE)

NO_TABLE_REASON = "The loader wrote no Shared_Table, so no observed row count exists to list next to the published counts."
MISSING_FIGURE_REASON = (
    "The Dataset_Record lacks the table row count or the project-site annotation count, "
    "so the two published values cannot be listed together."
)
UNCHECKED_REASON = (
    "The units and versions of the published counts are definition_unchecked. Every published value is listed "
    "with its unit, version and source next to the observed counts, and none is compared."
)


def _counts(ctx: StudyCheckContext) -> list[PublishedCount]:
    """The published counts of the Dataset_Record, in record order. None means none are recorded."""
    return list(ctx.record.counts or [])


def _expected(counts: list[PublishedCount]) -> dict[str, JsonValue]:
    """Every published value by figure ID. No value is chosen over another."""
    return {c.figure_id: c.value for c in counts}


def _sources(counts: list[PublishedCount]) -> tuple[str, ...]:
    """One text per published value with its figure ID, unit, version and Author_Source."""
    return tuple(f"{c.figure_id} (unit: {c.unit}; version: {c.version}): {c.author_source}" for c in counts)


def _published(counts: list[PublishedCount]) -> list[JsonValue]:
    """The working-report listing of every published value with its definition status."""
    listing: list[JsonValue] = []
    for c in counts:
        entry: dict[str, JsonValue] = {
            "figure_id": c.figure_id, "value": c.value, "unit": c.unit, "version": c.version,
            "definition_status": c.definition_status,
        }
        listing.append(entry)
    return listing


def _observed(ctx: StudyCheckContext) -> dict[str, JsonValue] | None:
    """Row, comment and annotator counts of the Shared_Table, or None when the loader wrote no Shared_Table."""
    if SHARED_TABLE_NAME not in load_checks(ctx).get("tables", []):
        return None
    rows = shared_rows(ctx)
    task_index, worker_index = SHARED_COLUMNS.index("task_id"), SHARED_COLUMNS.index("worker_id")
    comments = {row[task_index] for row in rows if row[task_index] is not None}
    annotators = {w for row in rows if (w := row[worker_index]) is not None and is_usable_worker_id(w)}
    return {"table_rows": len(rows), "distinct_comments": len(comments), "distinct_annotators": len(annotators)}


def _as_figure(count: PublishedCount) -> AuthorFigure:
    """A published count read as an author figure, for the shared comparison function."""
    return AuthorFigure(**count.model_dump())


def _combine(statuses: list[StudyStatus]) -> StudyStatus:
    """The one status of several comparisons: fail, then reported_difference, then not_verifiable, else pass."""
    if "fail" in statuses:
        return "fail"
    if "reported_difference" in statuses:
        return "reported_difference"
    return "not_verifiable" if "not_verifiable" in statuses else "pass"


def _verdict(
    ctx: StudyCheckContext, counts: list[PublishedCount], observed: dict[str, JsonValue] | None
) -> tuple[StudyStatus, str | None]:
    """The status and, for not_verifiable, its reason."""
    if observed is None:
        return "not_verifiable", NO_TABLE_REASON
    if not set(REQUIRED_FIGURES) <= {c.figure_id for c in counts}:
        return "not_verifiable", MISSING_FIGURE_REASON
    if any(c.definition_status == "definition_unchecked" for c in counts):
        return "not_verifiable", UNCHECKED_REASON
    rows = [_as_figure(c) for c in counts if c.figure_id in ROW_FIGURES]
    return _combine(status_for(rows, observed["table_rows"], ctx.record, NAME_GAP)), None


def check_count_gap(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """One result that lists every published count with its unit and version next to the observed counts."""
    counts = _counts(ctx)
    observed = _observed(ctx)
    status, reason = _verdict(ctx, counts, observed)
    details: dict[str, JsonValue] = {"published_counts": _published(counts)}
    return [
        StudyCheckResult(NAME_GAP, REQUIREMENTS_GAP, status, _expected(counts), observed, details, _sources(counts), reason)
    ]


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """The Measuring Hate Speech checks, in report order."""
    return (StudyCheckSpec((NAME_GAP,), REQUIREMENTS_GAP, check_count_gap),)
