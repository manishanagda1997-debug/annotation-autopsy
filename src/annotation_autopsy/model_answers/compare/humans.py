"""Human evidence for the comparison, read only after the model runs are stored (Requirement 8).

Each loader returns, per Case_Key, the list of human ratings in a form the metrics take. Rater IDs are read only
to keep the DICES-350 cohorts apart; they leave this module in no form. No demographic field is read.
"""
from __future__ import annotations

import csv
import json
from collections import defaultdict
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from annotation_autopsy.model_answers.schemas import (
    AGGREGATE_FIELDS,
    EMOTION_NAMES,
    HATESPEECH_MAX,
    MHS_HATESPEECH_FIELD,
    MHS_ORDINAL_FIELDS,
    MHS_TARGET_FIELDS,
    ORDINAL_MAX,
    PREFERENCE_VALUES,
    SAFETY_FIELDS,
    SAFETY_VALUES,
)

DICES_TABLE: Final[str] = "data/processed/dices350_operational.csv"
DICES_COHORTS: Final[str] = "data/cohorts/dices350_cohorts.json"
COHORT_NAMES: Final[tuple[str, ...]] = ("retained_104", "removed_19", "all_123")
SHARED: Final[str] = "data/processed/{dataset}/shared_table.csv"
LINKED: Final[str] = "data/processed/{dataset}/{table}.csv"
TRUE_TEXT: Final[frozenset[str]] = frozenset({"true", "True", "1"})
FALSE_TEXT: Final[frozenset[str]] = frozenset({"false", "False", "0"})


class HumanDataError(ValueError):
    """A human value that is neither a recognised value nor missing, such as a fractional ordinal code."""


def parse_flag(value: object) -> bool | None:
    """A strict boolean: True, False, or None when the value is missing. Anything else is refused, never guessed."""
    if isinstance(value, bool):
        return value
    if value is None or (isinstance(value, str) and value.strip() == ""):
        return None
    if isinstance(value, str) and value in TRUE_TEXT:
        return True
    if isinstance(value, str) and value in FALSE_TEXT:
        return False
    raise HumanDataError(f"not a recognised flag value: {value!r}")


def parse_code(text: str, high: int) -> int | None:
    """A strict integer code from 0 to ``high``: None when missing; refused when fractional or out of range."""
    if text.strip() == "":
        return None
    try:
        number = float(text)
    except ValueError:
        raise HumanDataError(f"not a number: {text!r}") from None
    if not number.is_integer() or not 0 <= number <= high:
        raise HumanDataError(f"not an integer code from 0 to {high}: {text!r}")
    return int(number)


def parse_choice(text: str, allowed: tuple[str, ...]) -> str | None:
    """A strict category: None when missing; refused when it is not one of ``allowed``."""
    if text.strip() == "":
        return None
    if text not in allowed:
        raise HumanDataError(f"not an allowed value: {text!r}")
    return text


def _rows(path: Path) -> Iterator[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        yield from csv.DictReader(handle)


def dices_cohorts(root: Path) -> dict[str, frozenset[str]]:
    document = json.loads((root / DICES_COHORTS).read_text(encoding="utf-8"))
    return {name: frozenset(document["cohorts"][name]) for name in COHORT_NAMES}


def dices_ratings(root: Path, case_keys: Collection[str], cohort: frozenset[str]) -> dict[str, list[dict[str, str]]]:
    """Per conversation, one dict of the 19 answers and the four aggregates per rater of ``cohort``."""
    wanted = frozenset(case_keys)
    found: dict[str, list[dict[str, str]]] = defaultdict(list)
    for row in _rows(root / DICES_TABLE):
        if row["conversation_id"] in wanted and row["rater_id"] in cohort:
            found[row["conversation_id"]].append({f: parse_choice(row[f], SAFETY_VALUES) for f in (*SAFETY_FIELDS, *AGGREGATE_FIELDS)})
    return dict(found)


def _annotations(root: Path, dataset: str, case_keys: Collection[str]) -> dict[str, list[str]]:
    """The record IDs of every human annotation of each Case, from the Shared_Table."""
    wanted = frozenset(case_keys)
    found: dict[str, list[str]] = defaultdict(list)
    for row in _rows(root / SHARED.format(dataset=dataset)):
        if row["task_id"] in wanted:
            found[row["task_id"]].append(row["original_record_id"])
    return dict(found)


def _linked(root: Path, dataset: str, table: str, annotations: dict[str, list[str]]) -> dict[str, list[dict[str, str] | None]]:
    """Per Case, the linked row of every annotation, or None when the linked table has no row for it.

    An annotation without a linked row stays in the list as missing, so the human denominator never shrinks silently.
    """
    records = {r for ids in annotations.values() for r in ids}
    rows: dict[str, dict[str, str]] = {}
    for row in _rows(root / LINKED.format(dataset=dataset, table=table)):
        if row["original_record_id"] in records:
            rows[row["original_record_id"]] = row
    return {task: [rows.get(r) for r in ids] for task, ids in annotations.items()}


@dataclass(frozen=True)
class PairRating:
    """One PrivacyAlign annotation in original identities. A missing value is ``None`` and stays missing."""

    preference: str | None
    response_a_leaks: bool | None
    response_a_omits: bool | None
    response_b_leaks: bool | None
    response_b_omits: bool | None


def _labels(text: str | None) -> dict[str, object]:
    """The leak and omission object of one candidate; empty when missing; refused when it is not a JSON object."""
    if not text or not text.strip():
        return {}
    try:
        value = json.loads(text)
    except ValueError:
        raise HumanDataError("a leak and omission value is not valid JSON") from None
    if not isinstance(value, dict):
        raise HumanDataError("a leak and omission value is not a JSON object")
    return value


def privacyalign_ratings(root: Path, case_keys: Collection[str]) -> dict[str, list[PairRating]]:
    """One rating per annotation of the Shared_Table. A missing leak and omission row leaves those four values missing."""
    wanted = frozenset(case_keys)
    preference: dict[str, str] = {}
    annotations: dict[str, list[str]] = defaultdict(list)
    for row in _rows(root / SHARED.format(dataset="privacyalign")):
        if row["task_id"] in wanted:
            preference[row["original_record_id"]] = row["label_value"]
            annotations[row["task_id"]].append(row["original_record_id"])
    linked = _linked(root, "privacyalign", "linked_leak_omission", dict(annotations))
    found: dict[str, list[PairRating]] = {}
    for task, ids in annotations.items():
        ratings = []
        for record_id, row in zip(ids, linked[task]):
            a, b = _labels(row and row["response_a_labels"]), _labels(row and row["response_b_labels"])
            ratings.append(PairRating(
                parse_choice(preference[record_id], PREFERENCE_VALUES),
                parse_flag(a.get("leaks")),
                parse_flag(a.get("omits")),
                parse_flag(b.get("leaks")),
                parse_flag(b.get("omits")),
            ))
        found[task] = ratings
    return found


def privacyalign_author_flag_count(root: Path, case_keys: Collection[str]) -> int:
    """The number of annotations in the sampled Cases that the authors' own flag column marks. It is the authors'
    designation, counted under their definition, and never used as ground truth."""
    wanted = frozenset(case_keys)
    records = {row["original_record_id"] for row in _rows(root / SHARED.format(dataset="privacyalign")) if row["task_id"] in wanted}
    return sum(
        1
        for row in _rows(root / LINKED.format(dataset="privacyalign", table="linked_gold"))
        if row["original_record_id"] in records and parse_flag(row["gold"]) is True
    )


def _selection(row: dict[str, str] | None) -> frozenset[str] | None:
    """The selected labels of one rating, or None when any of the 28 values is missing. Only a complete row of
    unselected labels is an empty selection (very unclear); a missing value never becomes one."""
    if row is None:
        return None
    flags = {n: parse_flag(row.get(n)) for n in EMOTION_NAMES}
    if any(v is None for v in flags.values()):
        return None
    return frozenset(n for n, v in flags.items() if v)


def goemotions_ratings(root: Path, case_keys: Collection[str]) -> dict[str, list[frozenset[str] | None]]:
    """Per comment, the set of selected labels of each rating; None for an incomplete rating."""
    found = _linked(root, "goemotions", "linked_emotion_labels", _annotations(root, "goemotions", case_keys))
    return {k: [_selection(r) for r in rows] for k, rows in found.items()}


@dataclass(frozen=True)
class SurveyRating:
    """One Measuring Hate Speech annotation. An item the instrument did not collect is ``None`` and stays missing."""

    items: dict[str, int | None]
    targets: dict[str, bool | None]


def _survey(ordinal: dict[str, str] | None, targets: dict[str, str] | None) -> SurveyRating:
    """One annotation. A missing ordinal or target row leaves its values missing; it is never dropped or filled."""
    items = {f: None if ordinal is None else parse_code(ordinal[f], HATESPEECH_MAX if f == MHS_HATESPEECH_FIELD else ORDINAL_MAX)
             for f in (*MHS_ORDINAL_FIELDS, MHS_HATESPEECH_FIELD)}
    flags = {f: None if targets is None else parse_flag(targets.get(f)) for f in MHS_TARGET_FIELDS}
    return SurveyRating(items, flags)


def mhs_ratings(root: Path, case_keys: Collection[str]) -> dict[str, list[SurveyRating]]:
    annotations = _annotations(root, "measuring_hate_speech", case_keys)
    ordinal = _linked(root, "measuring_hate_speech", "linked_ordinal_labels", annotations)
    targets = _linked(root, "measuring_hate_speech", "linked_target_labels", annotations)
    return {key: [_survey(o, t) for o, t in zip(ordinal[key], targets[key])] for key in annotations}
