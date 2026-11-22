"""Test vocabulary of demographic and professional column names (R5.13, design C4).

Independent of the source module so the regression test can compare the two. A name is
demographic when it is in an explicit per-dataset set, or when it STARTS with an
annotator-type prefix followed by an attribute word. ``target_race`` is not flagged.
"""

from __future__ import annotations

import re

ANNOTATOR_PREFIXES: tuple[str, ...] = ("annotator", "rater", "worker", "labeler", "crowdworker")
ATTRIBUTE_WORDS: tuple[str, ...] = (
    "gender", "sex", "race", "ethnicity", "age", "education", "income", "ideology", "religion",
    "nationality", "experience", "occupation", "job", "title", "organization", "organisation",
    "years", "practice",
)

DEMOGRAPHIC_PATTERN = re.compile(
    r"^(annotator|rater|worker|labeler|crowdworker)[_ .-]?"
    r"(gender|sex|race|ethnic\w*|age|education|income|ideology|religion|nationality|experience|occupation"
    r"|job\w*|title|organi[sz]ation\w*|years\w*|practice\w*)",
    re.IGNORECASE,
)


def is_demographic(name: str, explicit: frozenset[str] = frozenset()) -> bool:
    return name in explicit or DEMOGRAPHIC_PATTERN.match(name) is not None


def vocabulary_violations(columns: list[tuple[str, str]], explicit: frozenset[str] = frozenset()) -> list[str]:
    """``columns`` are (name, field_class) pairs. Names of shared or linked columns that match the
    vocabulary, and matching columns that are not research-only, are returned."""
    return [
        f"{name} ({field_class})"
        for name, field_class in columns
        if is_demographic(name, explicit) and field_class != "research_only"
    ]
