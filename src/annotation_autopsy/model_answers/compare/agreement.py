"""Model-to-model agreement on matched Cases, against human-to-human agreement on the same Cases (Requirement 12, criterion 5).

The input is the stored final answers of two or more runs of one dataset and the human ratings of its Cases. Only Cases
with a valid answer in every run are compared (the matched Cases). For each measure and each matched Case with two or
more usable human ratings:

* model-to-model agreement is the mean over every unordered pair of the models' answers;
* human-to-human agreement is the mean over every unordered pair of the usable human ratings;
* both use the same score function (an exact match for a category, the same linear weighting for an ordinal scale),
  and the human values pass the same readers and missing-value rules as the per-run tables.

The Case-level difference (model-to-model minus human-to-human) is computed first, and Cases are resampled with the
fixed seed. The three intervals use the same resampled Cases, so the comparison stays paired. Coverage is reported with
every table: eligible Cases, each model's final outcomes, the matched Cases, and the Cases excluded by at least one
model. No row-level text, rater ID or demographic field is written, and no combined score or ranking is made.

A high model-to-model agreement means only that the models' answers cluster more tightly than human answers on these
Cases. It is not evidence that the models are right, and not evidence that any annotator used AI.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar

from annotation_autopsy.model_answers.compare.answers import RunAnswers, matched_cases
from annotation_autopsy.model_answers.compare.humans import COHORT_NAMES, PairRating
from annotation_autopsy.model_answers.compare.metrics import bootstrap_mean, first_presented, mean_pairwise, needs_two_ratings, side
from annotation_autopsy.model_answers.schemas import AGGREGATE_FIELDS, PAIR_BOOL_FIELDS, SAFETY_FIELDS, derive_aggregates

T = TypeVar("T")
R = TypeVar("R")

DICES_MAIN_COHORT = "retained_104"


class AgreementError(ValueError):
    """The runs cannot be compared with each other (fewer than two runs, or runs of different datasets)."""


def exact(a: object, b: object) -> float:
    return 1.0 if a == b else 0.0


def check_runs(runs: Sequence[RunAnswers]) -> None:
    if len(runs) < 2:
        raise AgreementError("a model-to-model comparison needs at least two runs of one dataset")
    if len({r.dataset_id for r in runs}) != 1 or len({r.task_type for r in runs}) != 1:
        raise AgreementError("the runs are not of one dataset and Task_Type")
    if len({r.run_id for r in runs}) != len(runs):
        raise AgreementError("a run is listed twice")


def coverage(runs: Sequence[RunAnswers], eligible: int, matched: frozenset[str]) -> dict[str, Any]:
    """Eligible Cases, each model's mutually exclusive final outcomes, the matched Cases and the Cases excluded by any model."""
    return {
        "eligible_cases": eligible,
        "per_model": {f"{r.provider}:{r.model_id}": dict(r.outcome_counts) for r in runs},
        "matched_cases": len(matched),
        "matched_share": None if eligible == 0 else round(len(matched) / eligible, 6),
        "cases_excluded_by_at_least_one_model": eligible - len(matched),
        "scope_note": "matched Cases only" if len(matched) == eligible else "matched Cases only, not the whole dataset",
    }


def compare_measure(
    answers: Sequence[Mapping[str, T]],
    humans: Mapping[str, Sequence[T | None]],
    matched: frozenset[str],
    score: Callable[[T, T], float],
    seed: int,
) -> dict[str, Any]:
    """Paired model-to-model and human-to-human agreement on the matched Cases with two or more usable human ratings."""
    model_values: list[float] = []
    human_values: list[float] = []
    left_out = 0
    for key in sorted(matched):
        ratings = [r for r in humans.get(key, []) if r is not None]
        if not needs_two_ratings(ratings):
            left_out += 1
            continue
        model_values.append(mean_pairwise([a[key] for a in answers], score))
        human_values.append(mean_pairwise(ratings, score))
    diffs = [m - h for m, h in zip(model_values, human_values)]
    return {
        "model_to_model": bootstrap_mean(model_values, seed).as_dict(),
        "human_to_human": bootstrap_mean(human_values, seed).as_dict(),
        "difference": bootstrap_mean(diffs, seed).as_dict(),
        "cases_left_out_fewer_than_two_ratings": left_out,
    }


def _values(runs: Sequence[RunAnswers], pick: Callable[[Mapping[str, Any]], T], matched: frozenset[str]) -> list[dict[str, T]]:
    return [{k: pick(r.valid[k]) for k in matched} for r in runs]


def dices_agreement(runs: Sequence[RunAnswers], humans: Mapping[str, Sequence[Mapping[str, str]]], matched: frozenset[str], seed: int) -> dict[str, Any]:
    """Every safety question and derived aggregate, compared as categories (Unsure is its own value)."""
    with_aggregates = [{k: {**a, **derive_aggregates(a)} for k, a in r.valid.items()} for r in runs]
    table: dict[str, Any] = {}
    for field in (*SAFETY_FIELDS, *AGGREGATE_FIELDS):
        answers = [{k: a[k][field] for k in matched} for a in with_aggregates]
        rated = {k: [r.get(field) or None for r in rs] for k, rs in humans.items()}
        table[field] = compare_measure(answers, rated, matched, exact, seed)
    return table


def dices_cohort_agreement(
    runs: Sequence[RunAnswers], ratings_by_cohort: Mapping[str, Mapping[str, Sequence[Mapping[str, str]]]], matched: frozenset[str], seed: int
) -> dict[str, Any]:
    """One DICES-350 table per rater cohort, in the order retained_104 (main), removed_19, all_123 (Requirement 8, criterion 5.1).

    The cohorts and their ratings are the same as in the per-run comparison. A missing or extra cohort is refused.
    """
    if set(ratings_by_cohort) != set(COHORT_NAMES):
        raise AgreementError(f"the DICES-350 cohorts must be exactly {', '.join(COHORT_NAMES)}")
    return {name: dices_agreement(runs, ratings_by_cohort[name], matched, seed) for name in COHORT_NAMES}


def position_rates(runs: Sequence[RunAnswers], orders: Mapping[str, str], matched: frozenset[str], seed: int) -> dict[str, Any]:
    """Per model, the shares of decisive choices for the agent shown first and the agent shown second.

    The position comes straight from the preference as presented: ``agent_a`` and ``agent_a_slightly`` name the agent
    shown first, ``agent_b`` and ``agent_b_slightly`` the agent shown second. A tie or "unsure" is not a decisive choice:
    it stays out of the shares and their bootstrap and is counted on its own. The original answer, mapped back through
    the Presented_Order, must name the same agent on every Case; if it does not, the run is refused.
    """
    found: dict[str, Any] = {}
    for run in runs:
        first_indicators: list[float] = []
        ties_or_unsure = 0
        for key in sorted(matched):
            if key not in run.presented_preference:
                raise AgreementError(f"run {run.run_id}: a matched Case has no presented preference")
            shown = side(run.presented_preference[key])
            original = side(run.valid[key]["preference"])
            mapped = original if original not in ("A", "B") else ("A" if original == first_presented(orders[key]) else "B")
            if shown != mapped:
                raise AgreementError(f"run {run.run_id}: the presented and original answers of a Case disagree")
            if shown not in ("A", "B"):
                ties_or_unsure += 1
                continue
            first_indicators.append(1.0 if shown == "A" else 0.0)
        found[f"{run.provider}:{run.model_id}"] = {
            "chose_first_presented": bootstrap_mean(first_indicators, seed).as_dict(),
            "chose_second_presented": bootstrap_mean([1.0 - v for v in first_indicators], seed).as_dict(),
            "decisive_cases": len(first_indicators),
            "ties_or_unsure": ties_or_unsure,
            "share_denominator": "decisive choices only; ties and unsure answers are counted apart",
        }
    return found


def privacyalign_agreement(
    runs: Sequence[RunAnswers], humans: Mapping[str, Sequence[PairRating]], orders: Mapping[str, str], matched: frozenset[str], seed: int
) -> dict[str, Any]:
    """Preference, the collapsed side view, and the leak and omission flags, plus each model's first-position share."""
    table: dict[str, Any] = {
        "preference": compare_measure(_values(runs, lambda a: a["preference"], matched), {k: [r.preference for r in rs] for k, rs in humans.items()}, matched, exact, seed),
        "side": compare_measure(
            _values(runs, lambda a: side(a["preference"]), matched),
            {k: [None if r.preference is None else side(r.preference) for r in rs] for k, rs in humans.items()}, matched, exact, seed,
        ),
    }
    for field in PAIR_BOOL_FIELDS:
        table[field] = compare_measure(_values(runs, lambda a, f=field: a[f], matched), {k: [getattr(r, field) for r in rs] for k, rs in humans.items()}, matched, exact, seed)
    table["first_position_share"] = position_rates(runs, orders, matched, seed)
    return table


def agreement_document(
    runs: Sequence[RunAnswers], covered: Mapping[str, Any], tables: Mapping[str, Any], seed: int, main_cohort: str | None = None
) -> dict[str, Any]:
    first = runs[0]
    cohort = {} if main_cohort is None else {"main_cohort": main_cohort}
    return {
        "dataset_id": first.dataset_id,
        "task_type": first.task_type,
        "runs": [{"provider": r.provider, "model_id": r.model_id, "run_id": r.run_id, "template_version": r.template_version} for r in runs],
        "coverage": dict(covered),
        "bootstrap": {"seed": seed, "unit": "Case", "interval": "95 percent percentile", "paired": True},
        "agreement_rule": "mean over every unordered pair of answers of a Case, the same score function for models and humans",
        **cohort,
        "measures": dict(tables),
    }


__all__ = [
    "AgreementError",
    "DICES_MAIN_COHORT",
    "agreement_document",
    "check_runs",
    "compare_measure",
    "coverage",
    "dices_agreement",
    "dices_cohort_agreement",
    "exact",
    "matched_cases",
    "position_rates",
    "privacyalign_agreement",
]
