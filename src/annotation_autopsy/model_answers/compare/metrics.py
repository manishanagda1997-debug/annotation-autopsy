"""Per-dataset metric functions (Requirement 8, design "Metrics").

Every function works on one Case at a time and returns plain numbers. A Case with fewer than two human ratings is
left out of every measure here ("Needs 2+", decision O10) and counted by the caller. Rater IDs never reach these
functions: each takes a list of answers, one per rating. Intervals are a percentile bootstrap over Cases with a fixed
seed, so the repeated ratings of one Case always move together and never count as independent Cases.
"""
from __future__ import annotations

import random
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from itertools import combinations
from typing import Final, TypeVar

MIN_RATINGS: Final[int] = 2
BOOTSTRAP_REPS: Final[int] = 2000

T = TypeVar("T")


@dataclass(frozen=True)
class Interval:
    """The mean over Cases with a 95 percent percentile bootstrap interval."""

    mean: float | None
    low: float | None
    high: float | None
    cases: int

    def as_dict(self) -> dict[str, float | int | None]:
        return {"mean": _round(self.mean), "low": _round(self.low), "high": _round(self.high), "cases": self.cases}


def _round(value: float | None) -> float | None:
    return None if value is None else round(value, 6)


def needs_two_ratings(ratings: Sequence[object]) -> bool:
    """True when a Case has enough ratings for a measure marked "Needs 2+"."""
    return len(ratings) >= MIN_RATINGS


def bootstrap_mean(values: Sequence[float], seed: int, reps: int = BOOTSTRAP_REPS) -> Interval:
    """The mean of one value per Case and its 95 percent percentile interval, resampling Cases with replacement."""
    n = len(values)
    if n == 0:
        return Interval(None, None, None, 0)
    mean = sum(values) / n
    rng = random.Random(seed)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(reps))
    low = means[int(0.025 * (reps - 1))]
    high = means[int(0.975 * (reps - 1))]
    return Interval(mean, low, high, n)


def share_equal(model: T, ratings: Sequence[T]) -> float:
    """The share of ratings equal to the model answer."""
    return sum(1 for r in ratings if r == model) / len(ratings)


def leave_one_out_share(ratings: Sequence[T]) -> float:
    """Human baseline of ``share_equal``: each rating against the other ratings of the Case, averaged."""
    n = len(ratings)
    return sum(sum(1 for j, other in enumerate(ratings) if j != i and other == r) / (n - 1) for i, r in enumerate(ratings)) / n


def mean_pairwise(ratings: Sequence[T], score: Callable[[T, T], float]) -> float:
    """The mean of ``score`` over every unordered pair of ratings of one Case."""
    pairs = list(combinations(ratings, 2))
    return sum(score(a, b) for a, b in pairs) / len(pairs)


def mean_against(model: T, ratings: Sequence[T], score: Callable[[T, T], float]) -> float:
    """The mean of ``score`` between the model answer and each rating of one Case."""
    return sum(score(model, r) for r in ratings) / len(ratings)


def jaccard(a: frozenset[str], b: frozenset[str]) -> float:
    """Set overlap. Two empty selections agree fully, so a shared very-unclear answer counts as agreement."""
    if not a and not b:
        return 1.0
    return len(a & b) / len(a | b)


def absolute_difference(a: int, b: int) -> float:
    return float(abs(a - b))


def weighted_agreement(high: int) -> Callable[[int, int], float]:
    """Linear weighted agreement on a scale 0..high: 1 for the same value, 0 for opposite ends."""

    def score(a: int, b: int) -> float:
        return 1.0 - abs(a - b) / high

    return score


def side(preference: str) -> str:
    """The collapsed view of a PrivacyAlign preference: A, B, tie or unsure."""
    if preference.startswith("agent_a"):
        return "A"
    if preference.startswith("agent_b"):
        return "B"
    return preference


def first_presented(presented_order: str) -> str:
    """The original identity shown first: A in the original order, B in the swapped order."""
    return "A" if presented_order == "original" else "B"
