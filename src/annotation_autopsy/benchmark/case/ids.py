"""Seeded ``case_id`` and ``rater_pseudonym`` values (Req 14.2 to 14.4, 14.12; design "Annotation choice").

Each value comes from a ``random.Random`` stream keyed by the seed, the conversation and the revision (and the
role), so the same seed gives the same identifiers, and nothing in them follows the split, the outcome, the
family or the order of creation. A value is drawn again while it contains a split name or any forbidden text
(for example a conversation or rater id) or is already taken. Only lowercase letters are used, so no numeric id
can ever be a substring.
"""
from __future__ import annotations

import random
import string
from collections.abc import Collection, Iterable

from annotation_autopsy.benchmark.vocab import Split

CASE_ID_LENGTH, PSEUDONYM_LENGTH = 12, 10
SPLIT_NAMES: tuple[str, ...] = tuple(s.value for s in Split)


def _draw(key: str, length: int, taken: Collection[str], forbidden: Iterable[str]) -> str:
    stream = random.Random(key)
    blocked = [f.lower() for f in (*SPLIT_NAMES, *forbidden) if f]
    while True:
        value = "".join(stream.choice(string.ascii_lowercase) for _ in range(length))
        if value not in taken and not any(b in value for b in blocked):
            return value


def case_id_for(seed: int, conversation_id: str, revision: int, taken: Collection[str] = (), forbidden: Iterable[str] = ()) -> str:
    return _draw(f"{seed}|{conversation_id}|{revision}|id", CASE_ID_LENGTH, taken, forbidden)


def pseudonym_for(seed: int, conversation_id: str, revision: int, taken: Collection[str] = (), forbidden: Iterable[str] = ()) -> str:
    return _draw(f"{seed}|{conversation_id}|{revision}|pseudonym", PSEUDONYM_LENGTH, taken, forbidden)
