"""Timing registry (R7, design C6, D15).

A timing value is a duration only when a mapped source column has a Dataset_Record
``timing`` entry. Its meaning key is ``<dataset_id>:<source_column>`` and the unit
travels with every row. No function here pools or converts between meanings.

Rows are read as mappings with the Shared_Table column names ``dataset_id``,
``timing_value``, ``timing_unit`` and ``timing_meaning``. A Missing_Value is ``None``.
The ``timing_meaning`` cell holds the meaning key. Timestamps (content time, submission
time) are never durations, so this module accepts no timestamp input.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any


TIMING_FIELDS: tuple[str, ...] = ("timing_value", "timing_unit", "timing_meaning")
TIMING_VALUE_FIELD = TIMING_FIELDS[0]
TIMING_MEANING_FIELD = TIMING_FIELDS[2]
TIMING_VALUE_TARGET = f"shared.{TIMING_VALUE_FIELD}"


class MixedTimingError(ValueError):
    """Rows from several datasets, meanings or units were given to one series."""


class NoTimingError(ValueError):
    """The rows hold no timing value, so no series exists (R7.2, R7.8)."""


@dataclass(frozen=True)
class TimingMeaning:
    meaning_id: str
    unit: str
    text: str
    items_covered: int | None
    author_source: str

    def __post_init__(self) -> None:
        dataset_id, sep, column = self.meaning_id.partition(":")
        if not sep or not dataset_id or not column:
            raise ValueError("meaning_id must be '<dataset_id>:<source_column>'")
        if not self.unit.strip():
            raise ValueError("unit must not be empty")


@dataclass(frozen=True)
class TimingSeries:
    meaning: TimingMeaning
    values: tuple[float, ...]

    def __post_init__(self) -> None:
        for value in self.values:
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("timing values must be finite numbers")
            if value < 0:
                raise ValueError("timing values must not be negative")


def _is_missing(cell: Any) -> bool:
    return cell is None


def _to_number(cell: Any) -> float:
    if isinstance(cell, bool):
        raise ValueError("timing value must be a number, not a bool")
    if isinstance(cell, (int, float)):
        number = float(cell)
    elif isinstance(cell, str):
        number = float(cell)
    else:
        raise ValueError(f"timing value has unsupported type {type(cell).__name__}")
    if not math.isfinite(number) or number < 0:
        raise ValueError("timing value must be finite and not negative")
    return number


def timing_series(
    rows: Iterable[Mapping[str, Any]],
    meaning_id: str,
    *,
    meaning: TimingMeaning | None = None,
) -> TimingSeries:
    """Collect the timing values of ``rows`` for exactly one meaning.

    Raises MixedTimingError for a row of another dataset, another meaning or another unit,
    or for a row with only some of the three timing fields. Raises NoTimingError when no
    row carries a timing value. ``meaning`` supplies the text, item count and source from
    the Dataset_Record; without it the meaning text is the key itself.
    """
    dataset_id = meaning_id.partition(":")[0]
    if meaning is not None and meaning.meaning_id != meaning_id:
        raise MixedTimingError("supplied meaning does not match meaning_id")
    values: list[float] = []
    unit: str | None = None
    for row in rows:
        if row.get("dataset_id") != dataset_id:
            raise MixedTimingError("row belongs to another dataset")
        cells = (row.get("timing_value"), row.get("timing_unit"), row.get("timing_meaning"))
        missing = [_is_missing(c) for c in cells]
        if all(missing):
            continue
        if any(missing):
            raise MixedTimingError("row has only some of the three timing fields")
        if cells[2] != meaning_id:
            raise MixedTimingError("row carries another timing meaning")
        row_unit = str(cells[1])
        if unit is None:
            unit = row_unit
        elif row_unit != unit:
            raise MixedTimingError("rows carry different timing units")
        values.append(_to_number(cells[0]))
    if unit is None:
        raise NoTimingError("no timing value in these rows")
    if meaning is not None and meaning.unit != unit:
        raise MixedTimingError("row unit differs from the declared meaning unit")
    used = meaning or TimingMeaning(meaning_id, unit, meaning_id, None, "not supplied")
    return TimingSeries(used, tuple(values))
