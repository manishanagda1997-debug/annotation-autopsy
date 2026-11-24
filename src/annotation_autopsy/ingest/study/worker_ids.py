"""Worker ID usability, task counts and volume groups (R5.16, R9.11, R12.3, R12.15, design C5, C8).

Classification only. No function here changes a cell: an empty, whitespace-only, ``NA`` or
`` na `` ID is stored exactly as read, and ``is_usable_worker_id`` only says whether it can
serve as a Worker identity. A Worker_Key is the exact ID text, never trimmed or case-folded.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Literal, Protocol

VolumeGroup = Literal["low", "medium", "high"]
VOLUME_GROUPS: tuple[VolumeGroup, ...] = ("low", "medium", "high")
TERCILES = "terciles"
BOUNDS = "bounds"
TIE_TO_LOWER = "boundary_value_to_lower_group"


class VolumeRuleError(ValueError):
    """The Volume_Group rule is not one this code can apply."""


class VolumeRule(Protocol):
    """What ``assign_volume_groups`` reads. ``SamplingVolumeRule`` and ``SplitVolumeRule`` both have all four fields."""

    kind: str
    tie_rule: str


@dataclass(frozen=True)
class TaskCounts:
    """Task_Count per Worker_Key and the number of rows left out because the worker ID was unusable."""

    counts: Mapping[str, int]
    excluded_rows: int


def is_usable_worker_id(value: str | None) -> bool:
    """False only for a Missing_Value (None), an empty text and a whitespace-only text."""
    return value is not None and value.strip() != ""


def count_tasks(rows: Iterable[tuple[str | None, str | None]], eligible: frozenset[str]) -> TaskCounts:
    """Task_Count: DISTINCT eligible tasks per Worker_Key (design C8, R12.2, R12.15).

    ``rows`` are ``(worker_id, task_id)`` pairs, one per source row. A row whose worker ID is not
    usable is counted in ``excluded_rows`` (whatever its task) and never merged into one worker.
    A worker whose usable rows hold no eligible task has no entry. Counts depend on no ordering.
    """
    tasks: dict[str, set[str]] = {}
    excluded = 0
    for worker, task in rows:
        if not is_usable_worker_id(worker):
            excluded += 1
            continue
        if worker is not None and task is not None and task in eligible:
            tasks.setdefault(worker, set()).add(task)
    return TaskCounts({w: len(t) for w, t in tasks.items()}, excluded)


def _tercile_bounds(counts: Mapping[str, int]) -> tuple[float, float]:
    ordered = sorted(counts.values())
    n = len(ordered)
    return ordered[math.ceil(n / 3) - 1], ordered[math.ceil(2 * n / 3) - 1]


def check_volume_rule(rule: VolumeRule) -> None:
    """Raise ``VolumeRuleError`` unless ``rule`` is one this code can apply. The sampler and the splitter both call it.

    The tie rule must be ``boundary_value_to_lower_group``. The kind must be ``terciles`` or ``bounds``.
    Kind ``bounds`` needs both ``low_max`` and ``medium_max``, with ``low_max <= medium_max``.
    """
    if rule.tie_rule != TIE_TO_LOWER:
        raise VolumeRuleError(f"tie rule {rule.tie_rule!r} is not supported; expected {TIE_TO_LOWER!r}")
    if rule.kind == BOUNDS:
        low_max = getattr(rule, "low_max", None)
        medium_max = getattr(rule, "medium_max", None)
        if low_max is None or medium_max is None or low_max > medium_max:
            raise VolumeRuleError("kind 'bounds' needs low_max and medium_max with low_max <= medium_max")
    elif rule.kind != TERCILES:
        raise VolumeRuleError(f"volume group rule kind {rule.kind!r} is not 'terciles' or 'bounds'")


def assign_volume_groups(counts: Mapping[str, int], rule: VolumeRule) -> dict[str, VolumeGroup]:
    """Put every Worker_Key in exactly one group (R12.3).

    Terciles: ``t1 = c[ceil(n/3)-1]``, ``t2 = c[ceil(2n/3)-1]`` over the ascending counts; low is
    ``count <= t1``, medium ``t1 < count <= t2``, high ``count > t2``, so a count equal to a
    boundary goes to the lower group. Kind ``bounds`` takes ``low_max`` and ``medium_max`` from the
    rule instead. Equal counts everywhere give one group (low).
    """
    check_volume_rule(rule)
    if rule.kind == TERCILES:
        if not counts:
            return {}
        t1, t2 = _tercile_bounds(counts)
    else:
        t1, t2 = getattr(rule, "low_max"), getattr(rule, "medium_max")
    return {w: ("low" if c <= t1 else "medium" if c <= t2 else "high") for w, c in counts.items()}
