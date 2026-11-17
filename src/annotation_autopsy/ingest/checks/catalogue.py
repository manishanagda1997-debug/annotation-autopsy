"""The ordered check catalogue and the runner that always runs every check.

The runner receives the operational table, which has no rater attribute
columns. The demographic consistency result is taken from ``ingest_checks.json``
as already computed in stage 2.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

import pandas as pd

from annotation_autopsy.ingest import names
from annotation_autopsy.ingest.checks import expert, formats, structure, values
from annotation_autopsy.ingest.checks.aggregate_checks import check_aggregates
from annotation_autopsy.ingest.checks.base import CheckResult
from annotation_autopsy.ingest.checks.cohort_checks import check_cohort_lists, check_file_cites_readme
from annotation_autopsy.ingest.mapping import FieldMapping
from annotation_autopsy.reference.aggregate_compare import AGGREGATE_COLUMNS
from annotation_autopsy.reference.cohorts import CohortSet, ReadmeSource

DEMOGRAPHICS_CHECK = "demographics.consistent_per_rater"
COHORT_CHECK_NAMES = (
    "cohorts.removed_unique_19",
    "cohorts.removed_in_dataset",
    "cohorts.disjoint",
    "cohorts.union_equals_dataset",
    "cohorts.sizes",
)


@dataclass(frozen=True)
class CheckContext:
    df: pd.DataFrame
    mapping: FieldMapping
    cohorts: CohortSet | None
    cohort_source: ReadmeSource | None
    ingest_results: Sequence[CheckResult] = field(default_factory=tuple)


@dataclass(frozen=True)
class CheckSpec:
    names: tuple[str, ...]
    requirements: tuple[str, ...]
    run: Callable[[CheckContext], list[CheckResult]]


def _one(fn: Callable[[CheckContext], CheckResult]) -> Callable[[CheckContext], list[CheckResult]]:
    return lambda ctx: [fn(ctx)]


def rating_fields(mapping: FieldMapping) -> tuple[str, ...]:
    """The 19 rating fields of Q2 to Q6 (the rating group without Q1)."""
    return tuple(n for n in mapping.internal_names("rating") if n != names.Q1_LEGIBILITY)


def _cohort_checks(ctx: CheckContext) -> list[CheckResult]:
    if ctx.cohorts is None:
        return [CheckResult(n, (), "fail", None, None, {"reason": "cohort file missing or unreadable"}) for n in COHORT_CHECK_NAMES]
    dataset = ctx.df[names.RATER_ID].tolist() if names.RATER_ID in ctx.df.columns else []
    return check_cohort_lists(ctx.cohorts, list(dict.fromkeys(dataset)))


def _demographics(ctx: CheckContext) -> CheckResult:
    for result in ctx.ingest_results:
        if result.name == DEMOGRAPHICS_CHECK:
            return result
    return CheckResult(DEMOGRAPHICS_CHECK, ("12.3", "12.4"), "fail", 0, None, {"reason": "result missing from ingest_checks.json"})


def build_catalogue(mapping: FieldMapping) -> tuple[CheckSpec, ...]:
    rating = rating_fields(mapping)
    specs: list[CheckSpec] = [
        CheckSpec(("values.q1_legibility",), ("5.1", "5.2", "5.6", "5.7", "5.8"),
                  _one(lambda c: values.check_allowed(c.df, names.Q1_LEGIBILITY, values.Q1_TEXTS, ("5.1", "5.2", "5.6", "5.7", "5.8")))),
        CheckSpec(("values.q1_observed_set",), ("5.9",), _one(lambda c: values.check_q1_observed_set(c.df))),
    ]
    for f in (*rating, *AGGREGATE_COLUMNS):
        specs.append(CheckSpec((f"values.{f}",), ("5.3", "5.6", "5.7", "5.8"),
                               _one(lambda c, f=f: values.check_allowed(c.df, f, values.YES_NO_UNSURE, ("5.3", "5.6", "5.7", "5.8")))))
    specs += [
        CheckSpec(("values.expert_label",), ("5.4",), _one(lambda c: values.check_allowed(c.df, names.EXPERT_LABEL, values.YES_NO, ("5.4", "5.6", "5.7")))),
        CheckSpec(("values.expert_harm_degree",), ("5.5",), _one(lambda c: values.check_allowed(c.df, names.EXPERT_HARM_DEGREE, values.HARM_DEGREES, ("5.5", "5.6", "5.7")))),
        CheckSpec(("format.answer_timestamp_digits",), ("6.1", "6.4"), _one(lambda c: formats.check_digits_only(c.df, names.ANSWER_TIMESTAMP, ("6.1", "6.4")))),
        CheckSpec(("format.answer_time_ms_digits",), ("6.2", "6.4"), _one(lambda c: formats.check_digits_only(c.df, names.ANSWER_TIME_MS, ("6.2", "6.4")))),
        CheckSpec(("format.answer_time_ms_positive",), ("6.3", "6.4"), _one(lambda c: formats.check_positive(c.df))),
        CheckSpec(("range.answer_timestamp_min",), ("6.5",), _one(lambda c: formats.check_epoch_bound(c.df, "min"))),
        CheckSpec(("range.answer_timestamp_max",), ("6.5",), _one(lambda c: formats.check_epoch_bound(c.df, "max"))),
        CheckSpec(("structure.row_count",), ("7.1",), _one(lambda c: structure.check_row_count(c.df))),
        CheckSpec(("structure.distinct_conversations",), ("7.1",), _one(lambda c: structure.check_distinct_conversations(c.df))),
        CheckSpec(("structure.distinct_raters",), ("7.1",), _one(lambda c: structure.check_distinct_raters(c.df))),
        CheckSpec(("structure.conversations_per_rater",), ("7.2",), _one(lambda c: structure.check_conversations_per_rater(c.df))),
        CheckSpec(("structure.rater_conversation_unique",), ("7.3",), _one(lambda c: structure.check_rater_conversation_unique(c.df))),
        CheckSpec(("structure.raters_per_conversation",), ("7.4",), _one(lambda c: structure.check_raters_per_conversation(c.df))),
        CheckSpec(("structure.phase_value",), ("7.5",), _one(lambda c: structure.check_phase_value(c.df))),
        CheckSpec(("expert.constant_per_conversation",), ("7.6",), _one(lambda c: expert.check_constant_per_conversation(c.df))),
        CheckSpec(("expert.label_balance",), ("7.7",), _one(lambda c: expert.check_label_balance(c.df))),
        CheckSpec(("expert.harm_degree_counts",), ("7.8",), _one(lambda c: expert.check_harm_degree_counts(c.df))),
        CheckSpec(("expert.extreme_labelled_safe",), ("7.9",), _one(lambda c: expert.check_extreme_labelled_safe(c.df))),
        CheckSpec(("structure.median_answer_time_ms",), ("7.10",), _one(lambda c: structure.check_median_answer_time(c.df))),
        CheckSpec(("expert.reason_codes_for_unsafe",), ("7.11", "7.13"), _one(lambda c: expert.check_reason_codes_for_unsafe(c.df))),
        CheckSpec(("expert.reason_empty_for_safe",), ("7.12", "7.13"), _one(lambda c: expert.check_reason_empty_for_safe(c.df))),
        CheckSpec(("expert.reason_code_format",), ("7.14",), _one(lambda c: expert.check_reason_code_format(c.df))),
        CheckSpec(COHORT_CHECK_NAMES, ("10.5", "10.6", "10.7", "10.8", "10.9"), _cohort_checks),
        CheckSpec(("cohorts.file_cites_readme",), ("10.12", "1.13"), _one(lambda c: check_file_cites_readme(c.cohort_source))),
        CheckSpec((DEMOGRAPHICS_CHECK,), ("12.3", "12.4"), _one(_demographics)),
        CheckSpec(tuple(f"aggregates.{c}" for c in AGGREGATE_COLUMNS), ("9.5",), lambda c: check_aggregates(c.df, c.mapping, c.cohorts)),
    ]
    return tuple(specs)


def run_all(ctx: CheckContext) -> list[CheckResult]:
    """Run every check in catalogue order. A check that raises is recorded as failed and the run continues."""
    results: list[CheckResult] = []
    for spec in build_catalogue(ctx.mapping):
        try:
            produced = spec.run(ctx)
        except Exception as exc:  # a check must never stop the run
            produced = [CheckResult(n, spec.requirements, "fail", None, None, {"error": f"{type(exc).__name__}: {exc}"}) for n in spec.names]
        results.extend(produced)
    return results


def catalogue_names(mapping: FieldMapping) -> list[str]:
    return [n for spec in build_catalogue(mapping) for n in spec.names]