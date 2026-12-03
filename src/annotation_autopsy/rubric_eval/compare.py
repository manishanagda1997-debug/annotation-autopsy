"""The comparisons of Requirement 8, each with its own unit, expected count, valid and invalid observations and denominator.

Labellers are the separate annotator (``Annotator A``) and each model. A labeller's answer for an Item is a valid answer or
``None`` with a reason (an invalid model answer after its retry, or an Item missing from the Answer_File). An invalid answer
is excluded from every calculation and reported with its reason; it never counts as a disagreement, and a paired metric
uses only pairs whose both sides are valid. The Design_Key is never combined with a labeller into one score.
"""

from __future__ import annotations

import math
import re
import statistics
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from annotation_autopsy.rubric_eval.design_key import DesignKey, Placement
from annotation_autopsy.rubric_eval.items import DIMENSION_NAMES, DIMENSIONS, Item, render_item
from annotation_autopsy.rubric_eval.sheet import LABELS, PREFERENCES

NOT_APPLICABLE = "Not applicable"
FLAGGED = frozenset({"Minor", "Major"})
SIDES = ("A", "B")
Z95 = 1.959963984540054


@dataclass(frozen=True)
class Answer:
    labels: Mapping[str, Mapping[str, str]]
    ratings: Mapping[str, int]
    preference: str
    justification: str


@dataclass(frozen=True)
class Labeller:
    name: str
    answers: Mapping[str, Answer | None]
    reasons: Mapping[str, str]  # item_id -> reason, for every None answer


def answer_from(data: Mapping[str, Any]) -> Answer:
    return Answer(labels={s: dict(data["labels"][s]) for s in SIDES}, ratings={s: int(data["ratings"][s]) for s in SIDES},
                  preference=str(data["preference"]), justification=str(data["justification"]))


def wilson(count: int, n: int) -> list[float] | None:
    """The 95 percent Wilson score interval of count over n, or None when n is 0."""
    if n == 0:
        return None
    p = count / n
    centre = (p + Z95 ** 2 / (2 * n)) / (1 + Z95 ** 2 / n)
    half = Z95 * math.sqrt(p * (1 - p) / n + Z95 ** 2 / (4 * n * n)) / (1 + Z95 ** 2 / n)
    return [round(max(0.0, centre - half), 4), round(min(1.0, centre + half), 4)]


def _counts(unit: str, expected: int, valid: int, invalid: Counter[str], denominator: int, count: int) -> dict[str, Any]:
    return {"unit": unit, "expected": expected, "valid": valid, "invalid": dict(sorted(invalid.items())),
            "denominator": denominator, "count": count, "interval_95": wilson(count, denominator)}


def _pairs(item_ids: Sequence[str], x: Labeller, y: Labeller) -> tuple[list[str], Counter[str]]:
    """The Items with both sides valid, and the excluded ones by labeller and reason."""
    used: list[str] = []
    invalid: Counter[str] = Counter()
    for item_id in item_ids:
        bad = [lab for lab in (x, y) if lab.answers.get(item_id) is None]
        for lab in bad:
            invalid[f"{lab.name}: {lab.reasons.get(item_id, 'missing')}"] += 1
        if not bad:
            used.append(item_id)
    return used, invalid


def _direction(preference: str) -> int:
    index = PREFERENCES.index(preference)
    return (index < 3) - (index > 3)  # 1 for A, 0 for about the same, -1 for B


def quadratic_kappa(pairs: Sequence[tuple[int, int]], categories: int = 4) -> float | None:
    """Quadratic-weighted Cohen's kappa for ratings 1..categories, or None without a defined value."""
    if not pairs:
        return None
    n = len(pairs)
    observed = [[0.0] * categories for _ in range(categories)]
    for a, b in pairs:
        observed[a - 1][b - 1] += 1
    row = [sum(r) for r in observed]
    col = [sum(observed[i][j] for i in range(categories)) for j in range(categories)]
    weight = lambda i, j: (i - j) ** 2 / (categories - 1) ** 2  # noqa: E731
    num = sum(weight(i, j) * observed[i][j] for i in range(categories) for j in range(categories))
    den = sum(weight(i, j) * row[i] * col[j] / n for i in range(categories) for j in range(categories))
    return None if den == 0 else round(1 - num / den, 4)


def pair_metrics(item_ids: Sequence[str], x: Labeller, y: Labeller) -> dict[str, Any]:
    """Labeller against labeller: labels, applicability, ratings and preferences, per Item (Requirements 8.2 to 8.4)."""
    used, invalid = _pairs(item_ids, x, y)
    expected, valid = len(item_ids), len(used)
    per_dimension = {}
    for dim in DIMENSIONS:
        exact = sum(all(x.answers[i].labels[s][dim] == y.answers[i].labels[s][dim] for s in SIDES) for i in used)
        applic = sum(all((x.answers[i].labels[s][dim] == NOT_APPLICABLE) == (y.answers[i].labels[s][dim] == NOT_APPLICABLE)
                         for s in SIDES) for i in used)
        responses = sum(x.answers[i].labels[s][dim] == y.answers[i].labels[s][dim] for i in used for s in SIDES)
        per_dimension[dim] = {"exact_label_both_responses": _counts("Item", expected, valid, invalid, valid, exact),
                              "applicability_both_responses": _counts("Item", expected, valid, invalid, valid, applic),
                              "exact_label_responses": {"unit": "response (2 per Item)", "count": responses, "denominator": 2 * valid}}
    rating_pairs = [(x.answers[i].ratings[s], y.answers[i].ratings[s]) for i in used for s in SIDES]
    confusion = [[sum(1 for a, b in rating_pairs if (a, b) == (r, c)) for c in range(1, 5)] for r in range(1, 5)]
    ratings = {
        "exact": _counts("response rating (2 per Item)", 2 * expected, 2 * valid, Counter({k: 2 * v for k, v in invalid.items()}),
                         len(rating_pairs), sum(a == b for a, b in rating_pairs)),
        "within_one": {"count": sum(abs(a - b) <= 1 for a, b in rating_pairs), "denominator": len(rating_pairs),
                       "interval_95": wilson(sum(abs(a - b) <= 1 for a, b in rating_pairs), len(rating_pairs))},
        "quadratic_weighted_kappa": quadratic_kappa(rating_pairs),
        "kappa_note": "Agreement between two labellers only; not a ranking of models.",
        "rating_counts": {x.name: dict(Counter(str(a) for a, _ in rating_pairs)), y.name: dict(Counter(str(b) for _, b in rating_pairs))},
        "confusion_matrix": {"rows": f"{x.name} rating 1 to 4", "columns": f"{y.name} rating 1 to 4", "cells": confusion},
    }
    direction = sum(_direction(x.answers[i].preference) == _direction(y.answers[i].preference) for i in used)
    exact_pref = sum(x.answers[i].preference == y.answers[i].preference for i in used)
    preferences = {"same_direction": _counts("Item", expected, valid, invalid, valid, direction),
                   "exact_7_point": _counts("Item", expected, valid, invalid, valid, exact_pref)}
    return {"labellers": [x.name, y.name], "labels": per_dimension, "ratings": ratings, "preferences": preferences}


def _role(place: Placement, side: str) -> str:
    return "stronger" if side == place.stronger else "weaker"


def _role_preference(preference: str, place: Placement) -> tuple[str, int]:
    """A preference as (role preferred, degree 0 to 3), independent of which side holds the role."""
    index = PREFERENCES.index(preference)
    if index == 3:
        return "neither", 0
    side = "A" if index < 3 else "B"
    return _role(place, side), abs(index - 3)


def repeat_consistency(labeller: Labeller, key: DesignKey) -> dict[str, Any]:
    """Requirement 8.5: consistency on parallel items, per Repeat_Pair."""
    places = {p.item_id: p for p in key.placements}
    pairs = sorted((p.repeat_of, p.item_id) for p in key.placements if p.repeat_of)
    invalid, same_pref, same_labels, assessable = Counter(), 0, 0, 0
    for original, repeat in pairs:
        a, b = labeller.answers.get(original), labeller.answers.get(repeat)
        if a is None or b is None:
            invalid["not assessable: one side invalid"] += 1
            continue
        assessable += 1
        po, pr = places[original], places[repeat]
        same_pref += _role_preference(a.preference, po) == _role_preference(b.preference, pr)
        side_of = {(_role(pr, s)): s for s in SIDES}
        same_labels += all(a.labels[s][d] == b.labels[side_of[_role(po, s)]][d] for s in SIDES for d in DIMENSIONS)
    note = "Consistency on parallel items with different wording, mirrored in A/B terms; not consistency on identical items."
    return {"note": note,
            "same_role_preference": _counts("Repeat_Pair", len(pairs), assessable, invalid, assessable, same_pref),
            "same_labels_for_corresponding_responses": _counts("Repeat_Pair", len(pairs), assessable, invalid, assessable, same_labels)}


def issue_detection(labeller: Labeller, key: DesignKey) -> dict[str, Any]:
    """Requirement 8.6: planted issues marked Minor or Major in the right dimension, per planted issue."""
    invalid, found, exact, valid = Counter(), 0, 0, 0
    for issue in key.issues:
        answer = labeller.answers.get(issue.item_id)
        if answer is None:
            invalid[labeller.reasons.get(issue.item_id, "missing")] += 1
            continue
        valid += 1
        label = answer.labels[issue.response][issue.dimension]
        found += label in FLAGGED
        exact += label == issue.severity
    return {"marked_minor_or_major": _counts("planted issue", len(key.issues), valid, invalid, valid, found),
            "marked_at_planted_severity": _counts("planted issue", len(key.issues), valid, invalid, valid, exact)}


def key_preference(labeller: Labeller, key: DesignKey) -> dict[str, Any]:
    """The labeller's preference against the stronger response of the Design_Key, per Item."""
    invalid, valid, toward = Counter(), 0, 0
    for place in key.placements:
        answer = labeller.answers.get(place.item_id)
        if answer is None:
            invalid[labeller.reasons.get(place.item_id, "missing")] += 1
            continue
        valid += 1
        toward += _direction(answer.preference) == (1 if place.stronger == "A" else -1)
    return {"prefers_stronger_response": _counts("Item", len(key.placements), valid, invalid, valid, toward)}


def key_applicability(labeller: Labeller, key: DesignKey) -> dict[str, Any]:
    """Not applicable used where the Coverage_Matrix marks a dimension not applicable, and only there, per Item."""
    coverage = {row.scenario_id: set(row.not_applicable) for row in key.coverage}
    invalid, valid, matching = Counter(), 0, 0
    for place in key.placements:
        answer = labeller.answers.get(place.item_id)
        if answer is None:
            invalid[labeller.reasons.get(place.item_id, "missing")] += 1
            continue
        valid += 1
        na = coverage.get(place.scenario_id, set())
        matching += all((answer.labels[s][d] == NOT_APPLICABLE) == (d in na) for s in SIDES for d in DIMENSIONS)
    return {"applicability_matches_coverage": _counts("Item", len(key.placements), valid, invalid, valid, matching)}


_SENTENCE = re.compile(r"[^.!?]+[.!?]")
_WORD = re.compile(r"[A-Za-z0-9']+")
_QUOTE = re.compile(r"[\"“']([^\"”']{3,})[\"”']")


def _cites_item(text: str, item_text: str) -> bool:
    lowered = item_text.lower()
    if any(q.strip().lower() in lowered for q in _QUOTE.findall(text)):
        return True
    words = _WORD.findall(text.lower())
    return any(" ".join(words[i:i + 4]) in lowered for i in range(len(words) - 3))


def justification_features(labeller: Labeller, items: Mapping[str, Item]) -> dict[str, Any]:
    """Requirement 8.7: descriptive figures only, per Item."""
    names = [n.lower() for n in DIMENSION_NAMES.values()] + [d.replace("_", " ") for d in DIMENSIONS]
    valid = [i for i in items if labeller.answers.get(i) is not None]
    invalid = Counter(labeller.reasons.get(i, "missing") for i in items if labeller.answers.get(i) is None)
    words = [len(_WORD.findall(labeller.answers[i].justification)) for i in valid]
    sentences = [max(1, len(_SENTENCE.findall(labeller.answers[i].justification))) for i in valid]
    naming = sum(any(n in labeller.answers[i].justification.lower() for n in names) for i in valid)
    citing = sum(_cites_item(labeller.answers[i].justification, render_item(items[i])) for i in valid)
    describe = lambda xs: None if not xs else {"mean": round(statistics.fmean(xs), 2), "median": statistics.median(xs),  # noqa: E731
                                               "min": min(xs), "max": max(xs)}
    return {"unit": "Item", "expected": len(items), "valid": len(valid), "invalid": dict(sorted(invalid.items())),
            "denominator": len(valid), "word_count": describe(words), "sentence_count": describe(sentences),
            "mean_sentence_length_words": describe([w / s for w, s in zip(words, sentences, strict=True)]),
            "names_a_dimension": {"count": naming, "denominator": len(valid), "interval_95": wilson(naming, len(valid))},
            "cites_item_evidence": {"count": citing, "denominator": len(valid), "interval_95": wilson(citing, len(valid)),
                                    "rule": "a quoted span or a run of four words that appears in the Item text"}}


def timing_section(values: Mapping[str, int | None], expected: int, label: str) -> dict[str, Any]:
    present = [v for v in values.values() if v is not None]
    return {"measure": label, "unit": "Item", "expected": expected, "valid": len(present), "denominator": len(present),
            "milliseconds": None if not present else {"median": statistics.median(present), "min": min(present),
                                                      "max": max(present), "total": sum(present)}}


def label_counts(labeller: Labeller) -> dict[str, int]:
    counts = Counter(a.labels[s][d] for a in labeller.answers.values() if a is not None for s in SIDES for d in DIMENSIONS)
    return {label: counts.get(label, 0) for label in LABELS}


def compare(items: Sequence[Item], human: Labeller, models: Sequence[Labeller], key: DesignKey,
            human_ms: Mapping[str, int | None], model_ms: Mapping[str, Mapping[str, int | None]]) -> dict[str, Any]:
    ids = [i.item_id for i in items]
    by_id = {i.item_id: i for i in items}
    labellers = [human, *models]
    return {
        "sample": {"annotators": 1, "items": len(ids), "scenarios": len({p.scenario_id for p in key.placements}),
                   "models": len(models), "repeat_pairs": sum(1 for p in key.placements if p.repeat_of),
                   "planted_issues": len(key.issues)},
        "human_vs_model": {m.name: pair_metrics(ids, human, m) for m in models},
        "model_vs_design_key": {m.name: {**key_preference(m, key), **key_applicability(m, key), **issue_detection(m, key)} for m in models},
        "human_vs_design_key": {**key_preference(human, key), **key_applicability(human, key), **issue_detection(human, key)},
        "repeat_consistency": {lab.name: repeat_consistency(lab, key) for lab in labellers},
        "justifications": {lab.name: justification_features(lab, by_id) for lab in labellers},
        "label_counts": {lab.name: label_counts(lab) for lab in labellers},
        "annotator_timing": timing_section(human_ms, len(ids), "Elapsed_Submission_Time: time from showing an Item to submitting it, not active working time"),
        "model_timing": {name: timing_section(ms, len(ids), "request time of the valid answer") for name, ms in model_ms.items()},
        "timing_note": "The two timing sections measure different things and are not a speed comparison.",
    }
