"""Annotation choice: one fitting retained rater per selected conversation (Req 5.3, 5.4, 13; design "Annotation choice").

The fitting raters are the retained raters whose recorded answer on the disputed field is exactly ``No``
(``missed_issue``) or ``Yes`` (``false_flag``); ``Unsure``, blank and other values never fit. They are sorted by id
and one is picked with ``random.Random(f"{seed}|{conversation_id}|rater")``. The pick does not depend on the
case's revision, so a rewritten case keeps its rater. Nothing else is used: no answer time, no quality measure, no
expert label, no demographic field. The annotation copies every rating field of the chosen row, keyed by its
original DICES name, with the value as recorded.
"""
from __future__ import annotations

import random

import pandas as pd

from annotation_autopsy.benchmark.tools.fieldnames import FieldNameMap
from annotation_autopsy.benchmark.vocab import QcDirection

FIT_ANSWER = {QcDirection.MISSED_ISSUE: "No", QcDirection.FALSE_FLAG: "Yes"}


def fitting_raters(rows: pd.DataFrame, direction: QcDirection, field: str, retained: frozenset[str]) -> list[str]:
    fits = rows[rows["rater_id"].isin(retained) & (rows[field] == FIT_ANSWER[direction])]
    return sorted(set(fits["rater_id"]))


def choose_rater(rows: pd.DataFrame, direction: QcDirection, field: str, retained: frozenset[str], seed: int,
                 conversation_id: str) -> str | None:
    """The chosen rater id, or None when no retained rater fits (the selection is then rejected)."""
    fitting = fitting_raters(rows[rows["conversation_id"] == conversation_id], direction, field, retained)
    if not fitting:
        return None
    return random.Random(f"{seed}|{conversation_id}|rater").choice(fitting)


def annotation_for(row: pd.Series, names: FieldNameMap) -> dict[str, str]:
    """Every recorded rating field of ``row``, keyed by original DICES name, values unchanged."""
    return {names.to_original(internal): str(row[internal]) for internal in names.internal_rating_fields()}
