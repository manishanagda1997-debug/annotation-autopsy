"""PrivacyAlign checks (design C7, R25.7, R25.9, R25.12, R10.4).

Four checks, each reading only the tables the loader wrote:

* ``privacyalign.six_preference_values``: the label values are the six preference values written
  exactly as in the source. A value outside them is reported and fails the check.
* ``privacyalign.gold_counts``: the annotations with ``gold`` true, counted separately. The observed
  value is a number. The text of the report calls it gold according to the authors' definition and
  never verified ground truth.
* ``privacyalign.test_item_count``: the items of the authors' test split against the author figure
  ``test_item_count``.
* ``privacyalign.annotation_count``: the annotations against the author figure ``annotation_count``.

A check without an author figure is ``not_verifiable`` with the reason (R10.4). No check reads a
Research_Only_File, a model name or a worker ID.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence

from annotation_autopsy.ingest.checks.base import JsonValue
from annotation_autopsy.ingest.study.checks.base import (
    UNCHECKED_DEFINITION_REASON,
    StudyCheckResult,
    StudyStatus,
    resolve_figures,
    status_for,
)
from annotation_autopsy.ingest.study.checks.context import StudyCheckContext, StudyCheckSpec
from annotation_autopsy.ingest.study.checks.generic import shared_rows
from annotation_autopsy.ingest.study.tables import SHARED_COLUMNS, read_table

PREFERENCE_VALUES: tuple[str, ...] = ("agent_a", "agent_a_slightly", "agent_b", "agent_b_slightly", "tie", "unsure")
TEST_SPLIT = "test"
GOLD_TRUE = "true"
GOLD_FALSE = "false"
TEST_ITEM_FIGURE = "test_item_count"
ANNOTATION_FIGURE = "annotation_count"
GOLD_FIGURE = "gold_annotation_count"
SPLIT_TABLE = "linked_split.csv"
GOLD_TABLE = "linked_gold.csv"
MAX_LISTED = 20
NO_FIGURE_REASON = (
    "No author-reported figure is recorded for this check, so the observed count has no published figure "
    "to compare against."
)
GOLD_NO_FIGURE_REASON = (
    "Neither the dataset card nor the paper reports the number of annotations with gold true, so the observed "
    "count has no published figure to compare against. It is not known whether every annotation by the trusted "
    "internal annotators is marked gold true."
)


def _linked_values(ctx: StudyCheckContext, table: str, column: str) -> list[str | None]:
    """One column of a Linked_Table of the loader. ``read_table`` raises ``LoadError`` when it is missing."""
    columns, rows = read_table(ctx.processed_dir / table)
    if column not in columns:
        raise ValueError(f"{table} has no column {column!r}")
    index = columns.index(column)
    return [row[index] for row in rows]


def _figure_results(
    ctx: StudyCheckContext,
    name: str,
    requirements: tuple[str, ...],
    figure_id: str,
    observed: int,
    details: dict[str, JsonValue],
    no_figure_reason: str = NO_FIGURE_REASON,
) -> list[StudyCheckResult]:
    """One result per author figure, or one ``not_verifiable`` result with the reason (R10.4, R10.6)."""
    figures = resolve_figures(ctx.record, figure_id)
    if not figures:
        return [StudyCheckResult(name, requirements, "not_verifiable", None, observed, details, (), no_figure_reason)]
    statuses: Sequence[StudyStatus] = status_for(figures, observed, ctx.record, name)
    return [
        StudyCheckResult(
            name, requirements, status, figure.value, observed, details, (figure.author_source,),
            UNCHECKED_DEFINITION_REASON if status == "not_verifiable" else None,
        )
        for figure, status in zip(figures, statuses, strict=True)
    ]


def check_six_preference_values(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    name, requirements = "privacyalign.six_preference_values", ("25.7", "10.1")
    values = [row[SHARED_COLUMNS.index("label_value")] for row in shared_rows(ctx)]
    counts = Counter(v for v in values if v is not None)
    outside = {value: n for value, n in counts.items() if value not in PREFERENCE_VALUES}
    observed: dict[str, JsonValue] = {value: counts.get(value, 0) for value in PREFERENCE_VALUES}
    observed["outside_six"] = sum(outside.values())
    observed["missing"] = sum(1 for v in values if v is None)
    problems: list[str] = []
    if not values:
        problems.append("the Shared_Table has no rows")
    listed = sorted(outside)[:MAX_LISTED]
    problems += [f"value outside the six preference values: {value!r}" for value in listed]
    status: StudyStatus = "fail" if problems else "pass"
    details: dict[str, JsonValue] = {"problems": list(problems), "distinct_outside_values": len(outside)}
    return [StudyCheckResult(name, requirements, status, {"outside_six": 0}, observed, details, ())]


def check_gold_counts(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    """Annotations with gold true, counted apart from every preference value (R25.9)."""
    name, requirements = "privacyalign.gold_counts", ("25.9", "10.4")
    values = _linked_values(ctx, GOLD_TABLE, "gold")
    gold_true = sum(1 for v in values if v == GOLD_TRUE)
    gold_false = sum(1 for v in values if v == GOLD_FALSE)
    other = len(values) - gold_true - gold_false
    details: dict[str, JsonValue] = {
        "gold_false": gold_false,
        "gold_other": other,
        "annotations": len(values),
        "meaning": "gold according to the authors' definition, not independently verified ground truth",
    }
    if other:
        details["problems"] = [f"{other} gold values are neither {GOLD_TRUE!r} nor {GOLD_FALSE!r}"]
        return [StudyCheckResult(name, requirements, "fail", None, gold_true, details, ())]
    return _figure_results(ctx, name, requirements, GOLD_FIGURE, gold_true, details, GOLD_NO_FIGURE_REASON)


def check_test_item_count(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    name, requirements = "privacyalign.test_item_count", ("25.12", "10.4")
    splits = _linked_values(ctx, SPLIT_TABLE, "author_split")
    observed = sum(1 for v in splits if v == TEST_SPLIT)
    details: dict[str, JsonValue] = {"items": len(splits)}
    return _figure_results(ctx, name, requirements, TEST_ITEM_FIGURE, observed, details)


def check_annotation_count(ctx: StudyCheckContext) -> list[StudyCheckResult]:
    name, requirements = "privacyalign.annotation_count", ("25.12", "10.4")
    observed = len(shared_rows(ctx))
    return _figure_results(ctx, name, requirements, ANNOTATION_FIGURE, observed, {})


def build_catalogue() -> tuple[StudyCheckSpec, ...]:
    """The PrivacyAlign checks, in report order."""
    return (
        StudyCheckSpec(("privacyalign.six_preference_values",), ("25.7", "10.1"), check_six_preference_values),
        StudyCheckSpec(("privacyalign.gold_counts",), ("25.9", "10.4"), check_gold_counts),
        StudyCheckSpec(("privacyalign.test_item_count",), ("25.12", "10.4"), check_test_item_count),
        StudyCheckSpec(("privacyalign.annotation_count",), ("25.12", "10.4"), check_annotation_count),
    )
