"""Demographic key names that no dossier, decision file or import result may carry (rules S8 and DS7).

The exact names come from the project's rater attribute columns. The generic tokens catch the same
kind of field under other names. A key is flagged when its whole name is listed or when one of its
words (split at anything that is not a letter or digit) is a listed token. This module imports no UI library.
"""

from __future__ import annotations

import re
from typing import Any

DEMOGRAPHIC_NAMES: frozenset[str] = frozenset({"rater_gender", "rater_race", "rater_raw_race", "rater_age", "rater_education"})
DEMOGRAPHIC_TOKENS: frozenset[str] = frozenset(
    {"gender", "race", "ethnicity", "age", "religion", "nationality", "orientation", "sexuality", "education"}
)
HUMAN_DECISION_KEY = "human_decision"

KeyPath = tuple[str | int, ...]
_WORDS = re.compile(r"[^a-z0-9]+")


def is_demographic_key(key: str) -> bool:
    """True when ``key`` names a demographic attribute."""
    lowered = key.lower()
    return lowered in DEMOGRAPHIC_NAMES or bool(set(_WORDS.split(lowered)) & DEMOGRAPHIC_TOKENS)


def find_key_paths(data: Any, matches: Any, _prefix: KeyPath = ()) -> list[KeyPath]:
    """Paths of every key at any depth for which ``matches(key)`` is true, in document order."""
    found: list[KeyPath] = []
    if isinstance(data, dict):
        for key, value in data.items():
            path = (*_prefix, key)
            if matches(key):
                found.append(path)
            found.extend(find_key_paths(value, matches, path))
    elif isinstance(data, list):
        for index, item in enumerate(data):
            found.extend(find_key_paths(item, matches, (*_prefix, index)))
    return found


def demographic_key_paths(data: Any) -> list[KeyPath]:
    """Paths of every demographic-named key."""
    return find_key_paths(data, is_demographic_key)


def human_decision_key_paths(data: Any) -> list[KeyPath]:
    """Paths of every ``human_decision`` key."""
    return find_key_paths(data, lambda key: key == HUMAN_DECISION_KEY)
