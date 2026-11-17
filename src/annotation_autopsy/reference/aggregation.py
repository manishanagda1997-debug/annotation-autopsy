"""The DICES rule for combining one rater's answers (docs/unsure_and_ties.md).

Any Yes gives Yes. Otherwise any Unsure gives Unsure. Otherwise, when every
answer is No, the result is No. A blank, missing or unknown answer is rejected
and is never treated as No.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Literal

Answer = Literal["Yes", "No", "Unsure"]
VALID_ANSWERS: frozenset[str] = frozenset({"Yes", "No", "Unsure"})


class AggregationError(ValueError):
    """The answers cannot be combined: the collection is empty or holds an invalid answer."""


def aggregate_answers(answers: Iterable[object]) -> Answer:
    values = list(answers)
    if not values:
        raise AggregationError("cannot combine an empty collection of answers")
    for value in values:
        if not isinstance(value, str) or value not in VALID_ANSWERS:
            raise AggregationError(f"invalid answer {value!r}: expected exactly 'Yes', 'No' or 'Unsure'")
    if "Yes" in values:
        return "Yes"
    if "Unsure" in values:
        return "Unsure"
    return "No"