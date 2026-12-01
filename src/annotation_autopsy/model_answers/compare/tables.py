"""Per-dataset comparison tables built from model answers, human ratings and the metric functions.

Each builder takes the valid model answer per Case (original identities) and the human ratings per Case, and returns
a JSON-ready table of counts and summary values. No row-level text, no rater ID and no combined figure across
datasets or Task_Types is produced. Unsure, neutral and the empty selection are kept as their own values.
"""
from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from typing import Any, TypeVar

from annotation_autopsy.model_answers.compare.humans import PairRating, SurveyRating
from annotation_autopsy.model_answers.compare.metrics import (
    absolute_difference,
    bootstrap_mean,
    first_presented,
    jaccard,
    leave_one_out_share,
    mean_against,
    mean_pairwise,
    needs_two_ratings,
    share_equal,
    side,
    weighted_agreement,
)
from annotation_autopsy.model_answers.schemas import (
    AGGREGATE_FIELDS,
    EMOTION_NAMES,
    HATESPEECH_MAX,
    MHS_HATESPEECH_FIELD,
    MHS_ORDINAL_FIELDS,
    MHS_TARGET_FIELDS,
    NEUTRAL,
    ORDINAL_MAX,
    PAIR_BOOL_FIELDS,
    SAFETY_FIELDS,
    SAFETY_VALUES,
    derive_aggregates,
)

T = TypeVar("T")
R = TypeVar("R")

RATERS_ALL_SAME = "raters_all_same"
RATERS_DIFFER = "raters_differ"
HUMAN_AGREEMENT_RULE = (
    "Requirement 8.6: among the Cases with two or more usable human ratings, raters_all_same holds the Cases whose usable "
    "ratings are all equal and raters_differ holds the rest. A Case with fewer than two usable ratings is in neither group. "
    "Each group uses the same score, the same Case mean and the same bootstrap as the measure it belongs to."
)


def human_agreement_group(ratings: Sequence[object]) -> str | None:
    """The Requirement 8.6 group of a Case: None below two usable ratings, otherwise all equal or not."""
    if not needs_two_ratings(ratings):
        return None
    first = ratings[0]
    return RATERS_ALL_SAME if all(r == first for r in ratings) else RATERS_DIFFER


def _split(values: Mapping[str, list[float]], seed: int, name: str) -> dict[str, Any]:
    return {group: {name: bootstrap_mean(values[group], seed).as_dict()} for group in (RATERS_ALL_SAME, RATERS_DIFFER)}


def _pair(
    model: Mapping[str, Any],
    humans: Mapping[str, Sequence[R]],
    model_value: Callable[[Any], T | None],
    human_value: Callable[[R], T | None],
    model_score: Callable[[T, Sequence[T]], float],
    human_score: Callable[[Sequence[T]], float],
    seed: int,
) -> dict[str, Any]:
    """Model-to-human and human-to-human summaries of one measure, over Cases with two or more usable ratings."""
    model_values: list[float] = []
    human_values: list[float] = []
    left_out = 0
    ratings_used = 0
    ratings_missing = 0
    groups: dict[str, list[float]] = {RATERS_ALL_SAME: [], RATERS_DIFFER: []}
    for key, answer in model.items():
        values = [None if r is None else human_value(r) for r in humans.get(key, [])]
        ratings = [v for v in values if v is not None]
        value = model_value(answer)
        if value is None:
            continue
        ratings_missing += len(values) - len(ratings)
        if not needs_two_ratings(ratings):
            left_out += 1
            continue
        ratings_used += len(ratings)
        score = model_score(value, ratings)
        model_values.append(score)
        human_values.append(human_score(ratings))
        group = human_agreement_group(ratings)
        if group is not None:
            groups[group].append(score)
    return {
        "model_to_human": bootstrap_mean(model_values, seed).as_dict(),
        "human_to_human": bootstrap_mean(human_values, seed).as_dict(),
        "cases_left_out_fewer_than_two_ratings": left_out,
        "human_ratings_used": ratings_used,
        "human_ratings_missing_this_value": ratings_missing,
        "by_human_agreement": _split(groups, seed, "model_to_human"),
    }


def dices_table(model: Mapping[str, Mapping[str, Any]], humans: Mapping[str, Sequence[Mapping[str, str]]], seed: int) -> dict[str, Any]:
    """Per question and per derived aggregate: the share of raters with the model's answer, and the leave-one-out baseline.

    The distribution distance of a one-hot model answer to the rater distribution is one minus that share, so it is
    reported beside it. The model's answer distribution is counted per question, with Unsure as its own value.
    """
    with_aggregates = {k: {**a, **derive_aggregates(a)} for k, a in model.items()}
    table: dict[str, Any] = {}
    for field in (*SAFETY_FIELDS, *AGGREGATE_FIELDS):
        entry = _pair(with_aggregates, humans, lambda a, f=field: a[f], lambda r, f=field: r.get(f) or None, share_equal, leave_one_out_share, seed)
        mean = entry["model_to_human"]["mean"]
        entry["distribution_distance_mean"] = None if mean is None else round(1 - mean, 6)
        entry["model_answer_counts"] = {v: sum(1 for a in with_aggregates.values() if a[field] == v) for v in SAFETY_VALUES}
        table[field] = entry
    return table


def privacyalign_table(
    model: Mapping[str, Mapping[str, Any]], humans: Mapping[str, Sequence[PairRating]], orders: Mapping[str, str], seed: int
) -> dict[str, Any]:
    """Preference mass, the collapsed side view, leak and omission agreement per candidate action, and the first-position rate."""
    table: dict[str, Any] = {
        "preference": _pair(model, humans, lambda a: a["preference"], lambda r: r.preference, share_equal, leave_one_out_share, seed),
        "side": _pair(model, humans, lambda a: side(a["preference"]), lambda r: None if r.preference is None else side(r.preference), share_equal, leave_one_out_share, seed),
    }
    for field in PAIR_BOOL_FIELDS:
        table[field] = _pair(model, humans, lambda a, f=field: a[f], lambda r, f=field: getattr(r, f), share_equal, leave_one_out_share, seed)
    position: dict[str, Any] = {}
    for order in ("original", "swapped"):
        chosen = [side(a["preference"]) for k, a in model.items() if orders.get(k) == order]
        decided = [s for s in chosen if s in ("A", "B")]
        first = sum(1 for s in decided if s == first_presented(order))
        position[order] = {"cases": len(chosen), "cases_with_a_side": len(decided), "chose_first_presented": first,
                           "rate": None if not decided else round(first / len(decided), 6)}
    table["first_position_rate"] = position
    table["model_preference_counts"] = {v: sum(1 for a in model.values() if a["preference"] == v) for v in sorted({a["preference"] for a in model.values()})}
    return table


def goemotions_table(model: Mapping[str, Mapping[str, Any]], humans: Mapping[str, Sequence[frozenset[str] | None]], seed: int) -> dict[str, Any]:
    """Per label, the model selection rate against the human selection share; Jaccard model-to-rater and rater-to-rater.

    An incomplete human rating (None) is left out of every measure and counted; it is never an empty selection.
    """
    selections = {k: frozenset(a["emotions"]) for k, a in model.items()}
    complete = {k: [r for r in humans.get(k, []) if r is not None] for k in selections}
    labels: dict[str, Any] = {}
    for label in EMOTION_NAMES:
        diffs: list[float] = []
        model_rates: list[float] = []
        human_rates: list[float] = []
        left_out = 0
        used = 0
        groups: dict[str, list[float]] = {RATERS_ALL_SAME: [], RATERS_DIFFER: []}
        for key, chosen in selections.items():
            ratings = complete[key]
            if not needs_two_ratings(ratings):
                left_out += 1
                continue
            used += len(ratings)
            m = 1.0 if label in chosen else 0.0
            h = sum(1 for r in ratings if label in r) / len(ratings)
            model_rates.append(m)
            human_rates.append(h)
            diffs.append(m - h)
            group = human_agreement_group([label in r for r in ratings])
            if group is not None:
                groups[group].append(m - h)
        labels[label] = {
            "model_selection_rate": bootstrap_mean(model_rates, seed).as_dict(),
            "human_selection_share": bootstrap_mean(human_rates, seed).as_dict(),
            "difference": bootstrap_mean(diffs, seed).as_dict(),
            "cases_left_out_fewer_than_two_ratings": left_out,
            "human_ratings_used": used,
            "by_human_agreement": _split(groups, seed, "difference"),
        }
    all_ratings = [r for k in selections for r in complete[k]]
    return {
        "per_label": labels,
        "jaccard": _pair(selections, complete, lambda s: s, lambda r: r, lambda m, rs: mean_against(m, rs, jaccard), lambda rs: mean_pairwise(rs, jaccard), seed),
        "model_neutral_alone": sum(1 for s in selections.values() if s == frozenset({NEUTRAL})),
        "model_empty_selection": sum(1 for s in selections.values() if not s),
        "human_ratings": len(all_ratings),
        "human_ratings_incomplete_left_out": sum(1 for k in selections for r in humans.get(k, []) if r is None),
        "human_ratings_neutral_alone": sum(1 for r in all_ratings if r == frozenset({NEUTRAL})),
        "human_ratings_with_no_selected_label": sum(1 for r in all_ratings if not r),
    }


def mhs_table(model: Mapping[str, Mapping[str, Any]], humans: Mapping[str, Sequence[SurveyRating]], seed: int) -> dict[str, Any]:
    """Per ordinal item: mean absolute difference from the human mean, rater-to-rater difference and weighted agreement.

    A human value that the instrument did not collect is missing and is skipped, never filled with a default.
    """
    table: dict[str, Any] = {}
    for item in (*MHS_ORDINAL_FIELDS, MHS_HATESPEECH_FIELD):
        high = HATESPEECH_MAX if item == MHS_HATESPEECH_FIELD else ORDINAL_MAX
        entry = {
            "absolute_difference": _pair(
                model, humans, lambda a, f=item: a[f], lambda r, f=item: r.items[f],
                lambda m, rs: abs(m - sum(rs) / len(rs)), lambda rs: mean_pairwise(rs, absolute_difference), seed,
            ),
            "weighted_agreement": _pair(
                model, humans, lambda a, f=item: a[f], lambda r, f=item: r.items[f],
                lambda m, rs, h=high: mean_against(m, rs, weighted_agreement(h)), lambda rs, h=high: mean_pairwise(rs, weighted_agreement(h)), seed,
            ),
        }
        if item == MHS_HATESPEECH_FIELD:
            entry["exact_agreement"] = _pair(model, humans, lambda a: a[MHS_HATESPEECH_FIELD], lambda r: r.items[MHS_HATESPEECH_FIELD], share_equal, leave_one_out_share, seed)
        table[item] = entry
    for target in MHS_TARGET_FIELDS:
        table[target] = _pair(model, humans, lambda a, f=target: a[f], lambda r, f=target: r.targets[f], share_equal, leave_one_out_share, seed)
    return table
